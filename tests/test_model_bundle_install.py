"""Model release downloads are checksum-pinned and cannot escape staging."""
import hashlib
import io
import json
import tarfile
from unittest.mock import patch

import pytest

from backend.install_model_bundle import install


def archive(files):
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as bundle:
        for name, value in files:
            item = tarfile.TarInfo(name)
            if value is None:
                item.type = tarfile.SYMTYPE
                item.linkname = "/etc/passwd"
                bundle.addfile(item)
            else:
                item.size = len(value)
                bundle.addfile(item, io.BytesIO(value))
    return output.getvalue()


FILES = [("run/manifest.json", b"{}"), ("run/ranker.joblib", b"test-only model bytes"),
         ("gold/pois_clean.parquet", b"test-only catalog"), ("gold/feat_poi_stats_fold0.parquet", b"test-only stats")]


def download(payload, root, checksum=None):
    checksum = checksum or hashlib.sha256(payload).hexdigest()
    with patch("backend.install_model_bundle.urlopen", return_value=io.BytesIO(payload)):
        return install("https://release.example/bundle.tar.gz", checksum, root)


def test_atomic_install_and_offline_cache(tmp_path):
    payload = archive(FILES)
    target = download(payload, tmp_path)
    assert target.is_symlink()
    assert (target / "run/ranker.joblib").read_bytes() == FILES[1][1]
    with patch("backend.install_model_bundle.urlopen", side_effect=AssertionError("Unexpected network request")):
        assert install("https://release.example/bundle.tar.gz", hashlib.sha256(payload).hexdigest(), tmp_path) == target


@pytest.mark.parametrize("extra", [[("../escape", b"bad")], [("run/link", None)], [FILES[0]]])
def test_unsafe_or_duplicate_members_preserve_previous_release(tmp_path, extra):
    current = download(archive(FILES), tmp_path)
    previous = current.resolve()
    with pytest.raises(ValueError, match="unexpected, duplicate, or unsafe"):
        download(archive(FILES + extra), tmp_path)
    assert current.resolve() == previous
    assert not (tmp_path.parent / "escape").exists()
    assert not list(tmp_path.glob("model-install-*"))


def test_wrong_checksum_and_missing_files_preserve_previous_release(tmp_path):
    current = download(archive(FILES), tmp_path)
    previous = current.resolve()
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        download(archive(FILES), tmp_path, "0" * 64)
    with pytest.raises(ValueError, match="needs a run manifest"):
        download(archive(FILES[:-1]), tmp_path)
    assert current.resolve() == previous


def test_modified_cached_model_is_rejected(tmp_path):
    payload = archive(FILES)
    current = download(payload, tmp_path)
    (current / "run/ranker.joblib").write_bytes(b"modified")
    with pytest.raises(ValueError, match="modified"):
        download(payload, tmp_path)


@pytest.mark.parametrize("expanded", [False, True])
def test_size_limits_preserve_previous_release(tmp_path, expanded):
    current = download(archive(FILES), tmp_path)
    previous = current.resolve()
    files = list(FILES)
    files[1] = ("run/ranker.joblib", b"x" * 4096)
    payload = archive(files)
    # A compressed payload can pass download validation but exceed extraction limits.
    limit = len(payload) if expanded else len(payload) - 1
    message = "Expanded model archive exceeds" if expanded else "download limit"
    with patch("backend.install_model_bundle.MAX_BYTES", limit), patch(
        "backend.install_model_bundle.MAX_EXPANDED_BYTES", limit
    ):
        with pytest.raises(ValueError, match=message):
            download(payload, tmp_path)
    assert current.resolve() == previous
    assert not list(tmp_path.glob("model-install-*"))


def test_invalid_configuration_is_rejected_before_download(tmp_path):
    with pytest.raises(ValueError, match="HTTPS URL"):
        install("http://release.example/model", "0" * 64, tmp_path)
    with pytest.raises(ValueError, match="SHA-256"):
        install("https://release.example/model", "bad", tmp_path)


def test_render_requires_model_configuration_but_local_search_can_start(monkeypatch, capsys):
    from backend.install_model_bundle import main
    monkeypatch.delenv("TRIPWORLD_MODEL_BUNDLE_URL", raising=False)
    monkeypatch.delenv("TRIPWORLD_MODEL_BUNDLE_SHA256", raising=False)
    main()
    assert "No model download configured" in capsys.readouterr().out
    with pytest.raises(ValueError, match="place-search database is a separate artifact"):
        main(required=True)


def test_required_install_uses_configured_release(monkeypatch):
    from backend.install_model_bundle import main
    monkeypatch.setenv("TRIPWORLD_MODEL_BUNDLE_URL", "https://release.example/model.tar.gz")
    monkeypatch.setenv("TRIPWORLD_MODEL_BUNDLE_SHA256", "a" * 64)
    with patch("backend.install_model_bundle.install") as installer:
        main(required=True)
    installer.assert_called_once_with("https://release.example/model.tar.gz", "a" * 64)


def hybrid_files(*, wrong_path=False):
    files = dict(FILES)
    files["run/manifest.json"] = json.dumps({"model_version": "hybrid-test", "training": {"retrieval_mode": "hybrid"},
                                           "evaluation": {"fold": 0}}).encode()
    files.update({"hybrid/two_tower_fold0.pt": b"trusted checkpoint", "gold/poi_embeddings.npy": b"vectors",
                  "gold/poi_embedding_ids.parquet": b"ids", "catalogs/places.sqlite": b"matching search db",
                  "provenance/tripworld_provenance.zip": b"upstream notices", "run/rerank.json": b'{"beta":0.3}'})
    manifest = {"files": {role: {"file": path, "sha256": hashlib.sha256(files[name]).hexdigest()}
                         for role, path, name in [
                             ("checkpoint", "two_tower_fold0.pt", "hybrid/two_tower_fold0.pt"),
                             ("embeddings", "../gold/poi_embeddings.npy", "gold/poi_embeddings.npy"),
                             ("embedding_ids", "../gold/poi_embedding_ids.parquet", "gold/poi_embedding_ids.parquet")]}}
    if wrong_path:
        manifest["files"]["checkpoint"]["file"] = "../../outside.pt"
    files["hybrid/hybrid.manifest.json"] = json.dumps(manifest).encode()
    descriptor = {"format_version": 2, "retrieval_mode": "hybrid", "fold": 0, "model_version": "hybrid-test",
                  "files": {name: hashlib.sha256(value).hexdigest() for name, value in files.items()}}
    files["model-bundle.json"] = json.dumps(descriptor).encode()
    return files


def test_hybrid_install_preserves_all_assets_and_offline_cache(tmp_path):
    files = hybrid_files()
    payload = archive(list(files.items()))
    target = download(payload, tmp_path)
    assert (target / "run/rerank.json").read_bytes() == files["run/rerank.json"]
    assert (target / "hybrid/two_tower_fold0.pt").read_bytes() == files["hybrid/two_tower_fold0.pt"]
    assert (target / "catalogs/places.sqlite").read_bytes() == files["catalogs/places.sqlite"]
    with patch("backend.install_model_bundle.urlopen", side_effect=AssertionError("Unexpected network")):
        install("https://release.example/model.tar.gz", hashlib.sha256(payload).hexdigest(), tmp_path)


@pytest.mark.parametrize("failure", ["missing_checkpoint", "extra_fold", "bad_hash", "escape_reference", "wrong_mode", "wrong_version"])
def test_invalid_hybrid_bundle_cannot_replace_previous_release(tmp_path, failure):
    current = download(archive(FILES), tmp_path)
    previous = current.resolve()
    files = hybrid_files(wrong_path=failure == "escape_reference")
    descriptor = json.loads(files["model-bundle.json"])
    if failure == "missing_checkpoint":
        del files["hybrid/two_tower_fold0.pt"]
    elif failure == "extra_fold":
        files["gold/feat_poi_stats_fold1.parquet"] = b"foreign fold"
        descriptor["files"]["gold/feat_poi_stats_fold1.parquet"] = hashlib.sha256(b"foreign fold").hexdigest()
    elif failure == "bad_hash":
        descriptor["files"]["gold/poi_embeddings.npy"] = "0" * 64
    elif failure == "wrong_mode":
        descriptor["retrieval_mode"] = "popularity"
    elif failure == "wrong_version":
        descriptor["model_version"] = "another-model"
    files["model-bundle.json"] = json.dumps(descriptor).encode()
    with pytest.raises(ValueError):
        download(archive(list(files.items())), tmp_path)
    assert current.resolve() == previous
    assert not list(tmp_path.glob("model-install-*"))


def test_size_limits_are_enforced_without_changing_the_active_release(tmp_path, monkeypatch):
    current = download(archive(FILES), tmp_path)
    previous = current.resolve()
    monkeypatch.setattr("backend.install_model_bundle.MAX_EXPANDED_BYTES", 1)
    with pytest.raises(ValueError, match="Expanded"):
        download(archive(list(hybrid_files().items())), tmp_path)
    assert current.resolve() == previous
    monkeypatch.setattr("backend.install_model_bundle.MAX_BYTES", 1)
    with pytest.raises(ValueError, match="download limit"):
        download(archive(list(hybrid_files().items())), tmp_path)
    assert current.resolve() == previous
