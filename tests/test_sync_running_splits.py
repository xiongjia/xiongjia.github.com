"""Unit tests for scripts/sync_running_splits.py (rclone mocked)."""

from __future__ import annotations

import gzip
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import scripts.sync_running_splits as ss  # noqa: E402

CFG = {
    "mappings": [
        {
            "prefix": "assets/bucket/running/",
            "bucket": "web-assets",
            "remote_prefix": "data/metadata/running",
        }
    ],
    "running": {"data_key": "splits.json"},
}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    cache = tmp_path / "splits.json"
    cache.write_text('{"version": 1, "activities": []}', encoding="utf-8")
    monkeypatch.setattr(ss, "CACHE_FILE", cache)
    monkeypatch.setattr(ss, "load_env_files", lambda: None)
    monkeypatch.setattr(ss, "load_extra", lambda *a, **k: CFG)
    monkeypatch.setattr(ss, "resolve_remote", lambda *a, **k: "web-assets-rw")
    return cache


def _capture(monkeypatch):
    calls = []

    def _fake_run(cmd, **kwargs):
        payload = Path(cmd[2]).read_bytes() if Path(cmd[2]).is_file() else b""
        calls.append({"cmd": cmd, "payload": payload, "kwargs": kwargs})
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(ss, "run_rclone", _fake_run)
    return calls


def _main(monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", ["sync-running-splits", *argv])
    return ss.main()


def test_upload_gzips_and_sets_content_encoding(env, monkeypatch):
    calls = _capture(monkeypatch)
    assert _main(monkeypatch, ["--confirm"]) == 0
    assert len(calls) == 1
    cmd = calls[0]["cmd"]
    assert cmd[:2] == ["rclone", "copyto"]
    assert cmd[3] == "web-assets-rw:web-assets/data/metadata/running/splits.json"
    assert "--dry-run" not in cmd
    assert "--s3-no-check-bucket" in cmd
    assert cmd[cmd.index("--header-upload") + 1] == "Content-Encoding: gzip"
    assert "Content-Type: application/json" in cmd
    assert "--retries" in cmd
    assert calls[0]["kwargs"]["label"] == "sync-running-splits"
    # uploaded payload is gzip of the cache file
    assert calls[0]["payload"][:2] == b"\x1f\x8b"
    assert gzip.decompress(calls[0]["payload"]) == env.read_bytes()


def test_dry_run_by_default(env, monkeypatch):
    calls = _capture(monkeypatch)
    assert _main(monkeypatch, []) == 0
    assert "--dry-run" in calls[0]["cmd"]


def test_staged_temp_file_removed_after_upload(env, monkeypatch):
    staged = []
    monkeypatch.setattr(
        ss,
        "run_rclone",
        lambda cmd, **k: staged.append(Path(cmd[2])) or subprocess.CompletedProcess(cmd, 0),
    )
    assert _main(monkeypatch, ["--confirm"]) == 0
    assert staged and not staged[0].exists()


def test_missing_cache_fails(env, monkeypatch, tmp_path):
    monkeypatch.setattr(ss, "CACHE_FILE", tmp_path / "missing.json")
    monkeypatch.setattr(sys, "argv", ["sync-running-splits"])
    assert ss.main() == 1


def test_missing_running_mapping_fails(env, monkeypatch):
    monkeypatch.setattr(ss, "load_extra", lambda *a, **k: {"mappings": []})
    monkeypatch.setattr(sys, "argv", ["sync-running-splits"])
    with pytest.raises(SystemExit, match="no running mapping"):
        ss.main()
