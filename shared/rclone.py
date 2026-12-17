"""Run rclone commands direct-first, falling back to the configured proxy.

Mirrors the git / GitHub network policy (see ``scripts/git_bot.py::_git_net_routes``
and ``shared/github_api.py``): the developer's proxy is routinely slower and
flakier than the direct route, so direct is tried first and the proxy is only
used when direct fails.

rclone reads ``RCLONE_HTTP_PROXY`` explicitly (it wins over ``NO_PROXY`` and is
inherited by child processes), so the direct route strips every proxy env var
from the subprocess environment instead of relying on ``NO_PROXY``.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Mapping, Sequence

# Env vars that can route rclone through a proxy. RCLONE_HTTP_PROXY is rclone's
# native flag; the standard HTTP(S)_PROXY vars are honoured by rclone too (and
# exported by ``git_bot._apply_proxy`` in bot runs).
PROXY_ENV_KEYS = (
    "RCLONE_HTTP_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)

# Fallback proxy lookup order (rclone-native first, then standard env vars).
_PROXY_LOOKUP_KEYS = (
    "RCLONE_HTTP_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "BOT_HTTP_PROXY",
)

# Bound every network rclone call: rclone defaults (--retries 3 x
# --low-level-retries 10, --contimeout 60s, --timeout 5m) turn a broken route
# into a 15-20 minute hang before the error surfaces.
NETWORK_FLAGS: tuple[str, ...] = (
    "--contimeout",
    "15s",
    "--timeout",
    "60s",
    "--retries",
    "1",
    "--low-level-retries",
    "2",
)


def _base_env(env: Mapping[str, str] | None) -> dict[str, str]:
    return dict(os.environ if env is None else env)


def resolve_proxy(env: Mapping[str, str] | None = None) -> str:
    """Return the proxy URL to use as fallback (empty string when none)."""
    source = os.environ if env is None else env
    for key in _PROXY_LOOKUP_KEYS:
        value = str(source.get(key) or "").strip()
        if value:
            return value
    return ""


def direct_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Subprocess env for the direct route: all proxy vars removed."""
    result = _base_env(env)
    for key in PROXY_ENV_KEYS:
        result.pop(key, None)
    return result


def proxy_env(proxy: str, env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Subprocess env for the proxy route: pin rclone's own proxy var."""
    result = _base_env(env)
    for key in PROXY_ENV_KEYS:
        result.pop(key, None)
    result["RCLONE_HTTP_PROXY"] = proxy
    # Keep HTTPS_PROXY consistent for anything rclone hands off to helpers.
    result["HTTPS_PROXY"] = proxy
    result["HTTP_PROXY"] = proxy
    return result


def run(
    cmd: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    capture_output: bool = False,
    text: bool = False,
    timeout: float | None = None,
    label: str = "rclone",
) -> subprocess.CompletedProcess:
    """Run an rclone command direct-first, falling back to the proxy on failure.

    The first attempt runs with proxy env vars stripped; if it fails (non-zero
    exit or timeout) and a proxy is configured, the command is replayed through
    the proxy. Returns the last ``CompletedProcess`` (nonzero on failure).
    Raises ``subprocess.TimeoutExpired`` only when the final route times out.
    """
    proxy = resolve_proxy(env)
    routes: list[tuple[str, dict[str, str]]] = [("direct", direct_env(env))]
    if proxy:
        routes.append((f"proxy {proxy}", proxy_env(proxy, env)))

    proc: subprocess.CompletedProcess | None = None
    for index, (route_label, route_env) in enumerate(routes):
        has_fallback = index < len(routes) - 1
        try:
            proc = subprocess.run(
                list(cmd),
                env=route_env,
                capture_output=capture_output,
                text=text,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            if not has_fallback:
                raise
            print(
                f"⚠ {label}: {route_label} route timed out after {timeout}s — "
                f"retrying via {routes[index + 1][0]}",
                file=sys.stderr,
            )
            continue
        if proc.returncode == 0 or not has_fallback:
            return proc
        print(
            f"⚠ {label}: {route_label} route failed (exit {proc.returncode}) — "
            f"retrying via {routes[index + 1][0]}",
            file=sys.stderr,
        )
    assert proc is not None  # every route either returned or raised
    return proc
