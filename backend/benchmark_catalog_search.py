"""Compare unchanged catalog results and warm SQL latency on the same machine.

Run from the repository root with four catalog paths and an optional --output.
These are local SQL measurements, not deployed Render or browser timings.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, closing
import json
import math
from pathlib import Path
import sqlite3
import statistics
import time

from .destination_catalog import Catalog
from .place_catalog import normalize
from .place_search_index import query

PLACE_TERMS = ('coffee', 'museum', 'Fish House', 'Gold Course', 'zzzznoresults999',
               '東京', '東', 'co', 'café', 'กรุงเทพ', '%', '"', '')
DESTINATION_TERMS = ('Kyoto', 'London', 'London United Kingdom', 'L', 'Lo',
                     'Sao Paulo', '東京', 'กรุงเทพ', 'zzzznoresults999', '')
LEGACY_QUERY = """SELECT id, name, region_id AS tripworld_region_id,
    locality, category, lng, lat FROM places WHERE instr(search_name, ?) > 0
    ORDER BY sort_name, id LIMIT ? OFFSET ?"""


def measure(call, repetitions):
    call()  # Warm each connection/query before collecting samples.
    samples = []
    for _ in range(repetitions):
        started = time.perf_counter()
        call()
        samples.append((time.perf_counter() - started) * 1000)
    return {'median_ms': round(statistics.median(samples), 3),
            'p95_ms': round(sorted(samples)[math.ceil(.95 * len(samples)) - 1], 3),
            'samples_ms': [round(value, 3) for value in samples]}


def benchmark(paths, repetitions=10):
    report = {'scope': 'same-host warm SQL; not deployed API latency',
              'sqlite_version': sqlite3.sqlite_version, 'repetitions': repetitions,
              'size_bytes': {name: path.stat().st_size for name, path in paths.items()},
              'places': [], 'destinations': []}
    with ExitStack() as stack:
        before = stack.enter_context(closing(sqlite3.connect(paths['places_before'].resolve().as_uri() + '?mode=ro', uri=True)))
        after = stack.enter_context(closing(sqlite3.connect(paths['places_after'].resolve().as_uri() + '?mode=ro', uri=True)))
        for term in PLACE_TERMS:
            normalized = normalize(term)
            statement, arguments = query(normalized)
            for limit, offset in ((21, 0), (3, 7)):
                old = lambda: before.execute(LEGACY_QUERY, (normalized, limit, offset)).fetchall()
                new = lambda: after.execute(statement, (*arguments, limit, offset)).fetchall()
                if old() != new():
                    raise AssertionError(f'Place results differ: {term!r}, offset={offset}')
            arguments = (*arguments, 21, 0)
            old = lambda: before.execute(LEGACY_QUERY, (normalized, 21, 0)).fetchall()
            new = lambda: after.execute(statement, arguments).fetchall()
            record = {'q': term, 'results_equal': True,
                      'before': measure(old, repetitions), 'after': measure(new, repetitions)}
            record['plans'] = {
                'before': [row[3] for row in before.execute('EXPLAIN QUERY PLAN ' + LEGACY_QUERY, (normalized, 21, 0))],
                'after': [row[3] for row in after.execute('EXPLAIN QUERY PLAN ' + statement, arguments)]}
            report['places'].append(record)
            print(json.dumps(record, ensure_ascii=False), flush=True)
        old_dest = stack.enter_context(Catalog(paths['destinations_before']))
        new_dest = stack.enter_context(Catalog(paths['destinations_after']))
        for term in DESTINATION_TERMS:
            for offset in (0, 3, 20):
                if old_dest.search_page(term, limit=3, offset=offset) != new_dest.search_page(term, limit=3, offset=offset):
                    raise AssertionError(f'Destination results differ: {term!r}, offset={offset}')
            record = {'q': term, 'results_equal': True,
                      'before': measure(lambda: old_dest.search_page(term), repetitions),
                      'after': measure(lambda: new_dest.search_page(term), repetitions)}
            report['destinations'].append(record)
            print(json.dumps(record, ensure_ascii=False), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('places-before', 'places-after', 'destinations-before', 'destinations-after'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--repetitions', type=int, default=10)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.repetitions < 1:
        parser.error('--repetitions must be positive')
    paths = {name: getattr(args, name) for name in
             ('places_before', 'places_after', 'destinations_before', 'destinations_after')}
    report = benchmark(paths, args.repetitions)
    if args.output:
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    main()
