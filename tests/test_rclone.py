"""Unit tests for shared/rclone.py — direct-first proxy fallback routing."""

import subprocess
from pathlib import Path

import pytest

from shared import rclone

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_resolve_proxy_prefers_rclone_env():
    env = {
        "RCLONE_HTTP_PROXY": "http://rclone:1",
        "HTTPS_PROXY": "http://https:2",
        "BOT_HTTP_PROXY": "http://bot:3",
    }
    assert rclone.resolve_proxy(env) == "http://rclone:1"


def test_resolve_proxy_falls_back_to_https_proxy_and_bot_proxy():
    assert rclone.resolve_proxy({"HTTPS_PROXY": "http://https:2"}) == "http://https:2"
    assert rclone.resolve_proxy({"BOT_HTTP_PROXY": "http://bot:3"}) == "http://bot:3"
    assert rclone.resolve_proxy({}) == ""


def test_direct_env_strips_all_proxy_vars():
    env = {
        "PATH": "/bin",
        "RCLONE_HTTP_PROXY": "http://p:1",
        "HTTPS_PROXY": "http://p:1",
        "https_proxy": "http://p:1",
        "HTTP_PROXY": "http://p:1",
        "http_proxy": "http://p:1",
        "ALL_PROXY": "socks5://p:1",
        "NO_PROXY": "localhost",
    }
    direct = rclone.direct_env(env)
    assert direct == {"PATH": "/bin", "NO_PROXY": "localhost"}


def test_proxy_env_pins_rclone_proxy():
    env = {"PATH": "/bin", "HTTPS_PROXY": "http://old:9", "NO_PROXY": "r2.example"}
    routed = rclone.proxy_env("http://p:1", env)
    assert routed["RCLONE_HTTP_PROXY"] == "http://p:1"
    assert routed["HTTPS_PROXY"] == "http://p:1"
    assert routed["HTTP_PROXY"] == "http://p:1"
    assert routed["PATH"] == "/bin"


def test_run_direct_success_never_touches_proxy(monkeypatch):
    seen = []

    def _fake_run(cmd, **kwargs):
        seen.append((cmd, kwargs["env"]))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(rclone.subprocess, "run", _fake_run)
    env = {"PATH": "/bin", "RCLONE_HTTP_PROXY": "http://p:1"}
    proc = rclone.run(["rclone", "lsf", "r2:b/"], env=env)
    assert proc.returncode == 0
    assert len(seen) == 1
    assert "RCLONE_HTTP_PROXY" not in seen[0][1]


def test_run_falls_back_to_proxy_on_direct_failure(monkeypatch, capsys):
    seen = []

    def _fake_run(cmd, **kwargs):
        seen.append(kwargs["env"])
        rc = 1 if len(seen) == 1 else 0
        return subprocess.CompletedProcess(cmd, rc)

    monkeypatch.setattr(rclone.subprocess, "run", _fake_run)
    env = {"PATH": "/bin", "RCLONE_HTTP_PROXY": "http://p:1"}
    proc = rclone.run(["rclone", "copyto", "a", "b"], env=env)
    assert proc.returncode == 0
    assert len(seen) == 2
    assert "RCLONE_HTTP_PROXY" not in seen[0]
    assert seen[1]["RCLONE_HTTP_PROXY"] == "http://p:1"
    assert "direct route failed" in capsys.readouterr().err


def test_run_returns_nonzero_when_all_routes_fail(monkeypatch):
    seen = []

    def _fake_run(cmd, **kwargs):
        seen.append(kwargs["env"])
        return subprocess.CompletedProcess(cmd, 2)

    monkeypatch.setattr(rclone.subprocess, "run", _fake_run)
    env = {"RCLONE_HTTP_PROXY": "http://p:1"}
    proc = rclone.run(["rclone", "lsf", "r2:b/"], env=env)
    assert proc.returncode == 2
    assert len(seen) == 2


def test_run_without_proxy_runs_once(monkeypatch):
    seen = []

    def _fake_run(cmd, **kwargs):
        seen.append(kwargs["env"])
        return subprocess.CompletedProcess(cmd, 1)

    monkeypatch.setattr(rclone.subprocess, "run", _fake_run)
    proc = rclone.run(["rclone", "lsf", "r2:b/"], env={"PATH": "/bin"})
    assert proc.returncode == 1
    assert len(seen) == 1


def test_run_direct_timeout_falls_back_to_proxy(monkeypatch, capsys):
    seen = []

    def _fake_run(cmd, **kwargs):
        seen.append(kwargs["env"])
        if len(seen) == 1:
            raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(rclone.subprocess, "run", _fake_run)
    env = {"RCLONE_HTTP_PROXY": "http://p:1"}
    proc = rclone.run(["rclone", "lsf", "r2:b/"], env=env, timeout=5)
    assert proc.returncode == 0
    assert len(seen) == 2
    assert "route timed out" in capsys.readouterr().err


def test_run_proxy_timeout_raises(monkeypatch):
    def _fake_run(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(rclone.subprocess, "run", _fake_run)
    env = {"RCLONE_HTTP_PROXY": "http://p:1"}
    with pytest.raises(subprocess.TimeoutExpired):
        rclone.run(["rclone", "lsf", "r2:b/"], env=env, timeout=5)


def test_network_flags_are_bounded():
    flags = dict(zip(rclone.NETWORK_FLAGS[::2], rclone.NETWORK_FLAGS[1::2], strict=True))
    assert flags["--retries"] == "1"
    assert flags["--low-level-retries"] == "2"
    assert flags["--contimeout"] == "15s"
    assert flags["--timeout"] == "60s"
