"""Reindex existing exported catalogs atomically, using only the standard library.

Usage: python -m backend.index_catalogs places --source old.sqlite --output new.sqlite
       python -m backend.index_catalogs destinations --source old.sqlite --output new.sqlite
No cleaning rules, labels, IDs, or model features are modified.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory

from .destination_search_index import build_index as index_destinations
from .place_search_index import build_index as index_places


def reindex(kind: str, source: Path, output: Path) -> Path:
    source, output = source.resolve(), output.resolve()
    if kind not in ('places', 'destinations'):
        raise ValueError('Unknown catalog kind')
    if not source.is_file():
        raise FileNotFoundError(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='catalog-index-', dir=output.parent) as directory:
        temporary = Path(directory) / 'catalog.sqlite'
        shutil.copyfile(source, temporary)
        with closing(sqlite3.connect(temporary)) as con:
            con.execute('PRAGMA cache_size=-32768')
            (index_places if kind == 'places' else index_destinations)(con)
            if con.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise ValueError('Reindexed catalog integrity check failed')
        temporary.replace(output)
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=['places', 'destinations'])
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    print(reindex(args.kind, args.source, args.output))


if __name__ == '__main__':
    main()
