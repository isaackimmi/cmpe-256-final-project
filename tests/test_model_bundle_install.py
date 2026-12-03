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


def test_invalid_configuration_is_rejected_before_download(tmp_path):
    with pytest.raises(ValueError, match="HTTPS URL"):
        install("http://release.example/model", "0" * 64, tmp_path)
    with pytest.raises(ValueError, match="SHA-256"):
        install("https://release.example/model", "bad", tmp_path)
