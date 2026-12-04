"""The deployment packager preserves served results and long-tail configuration."""
import hashlib
import json
from unittest.mock import patch

from backend.install_model_bundle import install
from backend.package_model_bundle import package
from ml.ranking.online import OnlineRecommender, POPULARITY_PENALTY_FORMULA
from test_online_inference import fixture_files, DESTINATIONS, PARK


def test_package_and_clean_install_preserve_scores_and_rerank(fixture_files, tmp_path):
    gold, run = fixture_files
    (run / "rerank.json").write_text(json.dumps({"formula": POPULARITY_PENALTY_FORMULA, "popularity_penalty_beta": 0.3}))
    source = OnlineRecommender.from_bundle(run, gold, DESTINATIONS)
    before = source.recommend(PARK)
    output = tmp_path / "release.tar.gz"
    with patch("backend.package_model_bundle.Catalog") as catalog:
        catalog.return_value.__enter__.return_value.region_ids.return_value = DESTINATIONS
        checksum = package(run, gold, output)
    assert checksum == hashlib.sha256(output.read_bytes()).hexdigest()
    assert output.with_name(output.name + ".sha256").read_text().startswith(checksum)
    with patch("backend.install_model_bundle.urlopen", side_effect=lambda *a, **kw: output.open("rb")):
        installed = install("https://release.example/model.tar.gz", checksum, tmp_path / "clean")
    restored = OnlineRecommender.from_bundle(installed / "run", installed / "gold", DESTINATIONS)
    assert restored.recommend(PARK) == before
    assert restored.readiness()["popularity_penalty_beta"] == 0.3
