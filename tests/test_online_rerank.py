"""Serving-side popularity penalty (rerank.json) matches the offline sweep definition."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ml.ranking.online import POPULARITY_PENALTY_FORMULA, _pool_z, _read_popularity_penalty
from ml.serving_assets import ArtifactError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from rerank_sweep import rerank  # noqa: E402


def _write(run: Path, **config) -> None:
    (run / "rerank.json").write_text(json.dumps(config))


def test_missing_config_means_no_penalty(tmp_path):
    assert _read_popularity_penalty(tmp_path) == 0.0


def test_reads_valid_beta(tmp_path):
    _write(tmp_path, popularity_penalty_beta=0.3, formula=POPULARITY_PENALTY_FORMULA)
    assert _read_popularity_penalty(tmp_path) == 0.3


@pytest.mark.parametrize("config", [
    {"popularity_penalty_beta": 0.3, "formula": "something else"},
    {"popularity_penalty_beta": -0.1, "formula": POPULARITY_PENALTY_FORMULA},
    {"popularity_penalty_beta": 2.5, "formula": POPULARITY_PENALTY_FORMULA},
    {"popularity_penalty_beta": True, "formula": POPULARITY_PENALTY_FORMULA},
    {"popularity_penalty_beta": "0.3", "formula": POPULARITY_PENALTY_FORMULA},
    {"formula": POPULARITY_PENALTY_FORMULA},
])
def test_rejects_invalid_config(tmp_path, config):
    _write(tmp_path, **config)
    with pytest.raises(ArtifactError):
        _read_popularity_penalty(tmp_path)


def test_pool_z_handles_constant_values():
    assert np.array_equal(_pool_z(np.array([2.0, 2.0, 2.0])), np.zeros(3))


def test_online_order_matches_offline_sweep():
    rng = np.random.default_rng(0)
    ids = [f"p{i:02d}" for i in range(30)]
    scores = rng.normal(size=30)
    visits = rng.integers(0, 500, size=30)
    beta = 0.3
    online = _pool_z(scores) - beta * _pool_z(np.log1p(visits))
    online_order = pd.Series(online, index=ids).sort_values(ascending=False).index.tolist()
    offline = rerank(pd.DataFrame({"trip_id": 1, "poi_id": ids, "score": scores}),
                     pd.Series(np.log1p(visits), index=ids), beta)
    offline_order = offline.sort_values("score", ascending=False).poi_id.tolist()
    assert online_order == offline_order
    # The penalty must actually move popular places down.
    assert online_order != pd.Series(scores, index=ids).sort_values(ascending=False).index.tolist()
