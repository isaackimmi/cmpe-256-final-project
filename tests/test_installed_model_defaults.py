"""Installed hybrid assets are discovered without overriding operator-managed paths."""
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from backend.services.recommendations import RecommendationService


@pytest.mark.parametrize("custom", [False, True])
def test_installed_hybrid_is_only_used_with_installed_ranker_paths(tmp_path, monkeypatch, custom):
    active = tmp_path / "current"
    (active / "hybrid").mkdir(parents=True)
    (active / "hybrid/hybrid.manifest.json").write_text("{}")
    monkeypatch.setattr("backend.services.recommendations.ACTIVE", active)
    for key in ["TRIPWORLD_RANKER_RUN_DIR", "TRIPWORLD_GOLD_DIR", "TRIPWORLD_HYBRID_MANIFEST"]:
        monkeypatch.delenv(key, raising=False)
    if custom:
        monkeypatch.setenv("TRIPWORLD_RANKER_RUN_DIR", "/operator/run")
        monkeypatch.setenv("TRIPWORLD_GOLD_DIR", "/operator/gold")
    adapter = Mock()
    with patch("backend.services.recommendations.OnlineRecommender.from_bundle", return_value=adapter) as loader, \
         patch("backend.services.recommendations.verify_source") as verify:
        service = RecommendationService.from_environment(frozenset({"Q1"}))
    assert service.adapter is adapter
    args, kwargs = loader.call_args
    assert args[:2] == ((Path('/operator/run'), Path('/operator/gold')) if custom else (active / 'run', active / 'gold'))
    assert kwargs["hybrid_manifest"] == (None if custom else active / "hybrid/hybrid.manifest.json")
    verify.assert_called_once_with(args[1] / "pois_clean.parquet")
