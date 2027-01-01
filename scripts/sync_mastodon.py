"""Sync Mastodon posts from o3o.ca/@xiongjia into docs/moments.

Manual-trigger sync (no daemon): fetches public statuses newer than a
configurable start time, converts each one into a Moment file through
``scripts/create_moment.py``, and never syncs the same status twice.

Idempotency lives in the moment frontmatter: every synced moment carries a
top-level ``source: https://o3o.ca/@xiongjia/<id>`` field. Each run scans
``docs/moments/**`` for that field (and skips statuses whose id is already
present), so renames / clones / worktrees all work without any state file.

Settings live in ``docs/moments/mastodon-sync.yml`` (tracked, sibling of
``moment-data.yaml``); media downloads go to the git-ignored
``.cache/mastodon-sync/tmp/``:

    since: 2027-01-01T00:00:00+08:00   # written by --since (second precision)
    skip: [<status id>, ...]           # written by --skip-id (never sync)
    overrides:
      "<status id>":                   # per-status overrides (optional)
        place: Shanghai
        lng: 121.4737
        lat: 31.2304
        crs: gcj02
        region: shanghai
        tags: [general, food]
        text: Custom body (replaces the converted content)
        skip: false

Usage:
    uv run poe sync-mastodon                                # dry-run
    uv run poe sync-mastodon --since "2027-01-01 00:00:00"  # persist start time
    uv run poe sync-mastodon --confirm                      # write moments
    uv run poe sync-mastodon --fixture tests/fixtures/mastodon/status_114085502080393845.json \
        --dir /tmp/moments-test --no-upload --confirm       # offline test data

Behaviour highlights:
- Only ``visibility == "public"`` self-authored top-level statuses are synced
  (reblogs, replies and NeoDB link posts are skipped; overrides can exempt).
- Synced moments are always written with ``draft: true`` — remove the line
  after review to publish.
- Filenames get the ``mastodon-`` prefix (``mastodon-DD-HHMM.md``); a collision
  in the same minute becomes ``mastodon-DD-HHMM-2.md``.
- API / media failures are retried 3 times; an item that still fails is left
  unwritten (no half-baked moment) and retried on the next run. Failure lines
  name the status id, URL and reason only.
- Proxy comes from ``MASTODON_PROXY`` in ``.env`` (or ``https_proxy`` /
  ``HTTPS_PROXY``), else the local fallback ``http://127.0.0.1:1095``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

import httpx
import yaml

# bootstrap repo root so `shared/` is importable regardless of how this runs
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared.env import load_env_files

load_env_files()

REPO_ROOT = Path(__file__).resolve().parent.parent
INSTANCE = "https://o3o.ca"
ACCT = "xiongjia"
DEFAULT_CONFIG = REPO_ROOT / "docs" / "moments" / "mastodon-sync.yml"
DEFAULT_CACHE_DIR = REPO_ROOT / ".cache" / "mastodon-sync" / "tmp"
CREATE_MOMENT = REPO_ROOT / "scripts" / "create_moment.py"

FILENAME_PREFIX = "mastodon-"
LOCAL_TZ = timezone(timedelta(hours=8))  # Asia/Shanghai (no DST)
PROXY_ENV_ORDER = ("MASTODON_PROXY", "https_proxy", "HTTPS_PROXY")
DEFAULT_PROXY = "http://127.0.0.1:1095"
DEFAULT_DIR = "docs/moments"

API_TIMEOUT = 30.0
MEDIA_TIMEOUT = 120.0
PAGE_LIMIT = 40
MAX_RETRIES = 3
RETRY_BASE_DELAY = 1.0
PAGE_SLEEP = 0.2

# Mastodon custom emoji shortcodes → unicode (unknown shortcodes stay as-is)
EMOJI_MAP = {
    "star_solid": "★",
    "star_empty": "☆",
    "star_half": "✩",
}

_STATUS_ID_RE = re.compile(r"/(\d+)/?$")
_SOURCE_LINE_RE = re.compile(r"^source:\s*(.+?)\s*$")
_EMOJI_RE = re.compile(r":([A-Za-z0-9_+-]+):")
_NEODB_RE = re.compile(r"neodb\.social/")
_CAPTION_UNSAFE_RE = re.compile(r"[\r\n|]+")


class SyncError(Exception):
    """A per-item sync failure (message is shown to the user as-is)."""


# ---------------------------------------------------------------------------
# settings (since / skip / overrides) in docs/moments/mastodon-sync.yml
# ---------------------------------------------------------------------------


def parse_since(raw: str) -> datetime:
    """Parse a start time (second precision) into an aware datetime.

    Accepts ``YYYY-MM-DD``, ``YYYY-MM-DD HH:MM[:SS]`` and ISO 8601 (with
    ``T`` / offset / ``Z``); naive values are interpreted in Asia/Shanghai.
    Raises ValueError on anything else.
    """
    s = str(raw).strip()
    if not s:
        raise ValueError("empty datetime")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=LOCAL_TZ)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"unsupported datetime: {raw!r}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=LOCAL_TZ)
    return dt


def coerce_since(value) -> datetime | None:
    """Config ``since`` value → aware datetime (YAML may hand us datetime/date)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=LOCAL_TZ)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=LOCAL_TZ)
    return parse_since(str(value))


def load_config(path: Path) -> dict:
    """Load mastodon-sync.yml (missing/empty → defaults); keys are normalized."""
    if not path.is_file():
        return {"skip": [], "overrides": {}}
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: config must be a YAML mapping")
    cfg = dict(raw)
    skip = cfg.get("skip") or []
    cfg["skip"] = [str(x) for x in skip] if isinstance(skip, list) else []
    overrides = cfg.get("overrides") or {}
    cfg["overrides"] = (
        {str(k): (v if isinstance(v, dict) else {}) for k, v in overrides.items()}
        if isinstance(overrides, dict)
        else {}
    )
    return cfg


def save_config(path: Path, cfg: dict) -> None:
    """Write settings back (since/skip first, unknown manual keys preserved)."""
    data = dict(cfg)
    ordered: dict = {}
    if "since" in data:
        ordered["since"] = data.pop("since")
    ordered["skip"] = list(data.pop("skip", []) or [])
    ordered["overrides"] = data.pop("overrides", {}) or {}
    ordered.update(data)  # keep unknown keys a user may have added
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(ordered, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# proxy / HTTP client
# ---------------------------------------------------------------------------


def resolve_proxy(cli_proxy: str | None = None, no_proxy: bool = False) -> str | None:
    """Proxy URL for Mastodon requests (``None`` = direct connection)."""
    if no_proxy:
        return None
    if cli_proxy:
        return cli_proxy
    for var in PROXY_ENV_ORDER:
        value = os.environ.get(var)
        if value:
            return value
    return DEFAULT_PROXY


_MEDIA_TYPES = ("image", "video", "gifv")


def _retry_delay(resp, attempt: int) -> float:
    """Seconds to wait before retrying attempt ``attempt`` (honors Retry-After)."""
    if resp.status_code == 429:
        retry_after = resp.headers.get("Retry-After")
        try:
            if retry_after:
                return float(retry_after)
        except ValueError:
            pass
    return RETRY_BASE_DELAY * (2 ** (attempt - 1))


class MastodonClient:
    """Minimal Mastodon REST client with retry/backoff (proxy-aware)."""

    def __init__(self, proxy: str | None):
        # trust_env=False: an explicit proxy (or --no-proxy) must win over
        # HTTP(S)_PROXY env vars httpx would otherwise pick up on its own.
        self._client = httpx.Client(
            proxy=proxy, timeout=API_TIMEOUT, follow_redirects=True, trust_env=False
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> MastodonClient:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def _get_json(self, url: str, params: dict | None = None) -> object:
        last = ""
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                resp = self._client.get(url, params=params)
            except httpx.HTTPError as exc:
                last = str(exc)
            else:
                if resp.status_code == 429 or resp.status_code >= 500:
                    last = f"HTTP {resp.status_code}"
                    if attempt < MAX_RETRIES:
                        time.sleep(_retry_delay(resp, attempt))
                        continue
                elif resp.status_code >= 400:
                    raise SyncError(f"HTTP {resp.status_code} from {url}")
                else:
                    return resp.json()
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_BASE_DELAY * (2 ** (attempt - 1)))
        raise SyncError(f"request failed after {MAX_RETRIES} retries: {last}")

    def lookup_account_id(self, acct: str = ACCT) -> str:
        data = self._get_json(f"{INSTANCE}/api/v1/accounts/lookup", {"acct": acct})
        if not isinstance(data, dict) or "id" not in data:
            raise SyncError(f"account lookup failed for {acct!r}")
        return str(data["id"])

    def fetch_status(self, status_id: str) -> dict:
        data = self._get_json(f"{INSTANCE}/api/v1/statuses/{status_id}")
        if not isinstance(data, dict):
            raise SyncError(f"unexpected status payload for {status_id}")
        return data

    def fetch_statuses(self, account_id: str, since: datetime) -> list[dict]:
        """All statuses with ``created_at >= since`` (stops once older)."""
        statuses: list[dict] = []
        max_id: str | None = None
        while True:
            params: dict = {"limit": PAGE_LIMIT}
            if max_id:
                params["max_id"] = max_id
            page = self._get_json(f"{INSTANCE}/api/v1/accounts/{account_id}/statuses", params)
            if not isinstance(page, list) or not page:
                break
            stop = False
            for status in page:
                if status_datetime(status) < since:
                    stop = True
                    break
                statuses.append(status)
            if stop or len(page) < PAGE_LIMIT:
                break
            max_id = str(page[-1]["id"])
            time.sleep(PAGE_SLEEP)
        return statuses

    def download(self, url: str, retries: int = MAX_RETRIES) -> bytes:
        """GET media bytes with retries (429/5xx/network errors)."""
        last = ""
        for attempt in range(1, retries + 1):
            try:
                resp = self._client.get(url, timeout=MEDIA_TIMEOUT)
            except httpx.HTTPError as exc:
                last = str(exc)
            else:
                if resp.status_code == 429 or resp.status_code >= 500:
                    last = f"HTTP {resp.status_code}"
                    if attempt < retries:
                        time.sleep(_retry_delay(resp, attempt))
                        continue
                elif resp.status_code >= 400:
                    raise SyncError(f"download failed: HTTP {resp.status_code}")
                else:
                    return resp.content
            if attempt < retries:
                time.sleep(RETRY_BASE_DELAY * (2 ** (attempt - 1)))
        raise SyncError(f"download failed after {retries} retries: {last}")


# ---------------------------------------------------------------------------
# status helpers / HTML → Markdown / emoji
# ---------------------------------------------------------------------------


def status_datetime(status: dict) -> datetime:
    """Status ``created_at`` as an aware UTC datetime."""
    raw = status.get("created_at")
    if not isinstance(raw, str) or not raw:
        raise SyncError("status has no created_at")
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SyncError(f"unparseable created_at: {raw!r}") from exc
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def status_source_url(status: dict) -> str:
    """Canonical original-post URL stored in the moment's ``source:`` field."""
    url = status.get("url") or status.get("uri")
    if isinstance(url, str) and url.strip():
        return url.strip()
    return f"{INSTANCE}/@{ACCT}/{status.get('id', '')}"


def extract_status_id(value: str) -> str | None:
    """Pull the numeric status id out of a ``source:`` value.

    Handles plain ids, ``https://o3o.ca/@xiongjia/<id>`` and
    ``https://o3o.ca/users/xiongjia/statuses/<id>`` (optionally quoted).
    """
    raw = str(value).strip().strip('"').strip("'").strip()
    if raw.isdigit():
        return raw
    parsed = urlparse(raw)
    candidate = parsed.path if parsed.scheme else raw.split("?", 1)[0].split("#", 1)[0]
    match = _STATUS_ID_RE.search(candidate.rstrip())
    return match.group(1) if match else None


def status_tags(status: dict) -> list[str]:
    """Hashtag names from the API payload (lowercased, deduped, order kept)."""
    tags: list[str] = []
    for item in status.get("tags") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip().lower()
        if name and name not in tags:
            tags.append(name)
    return tags


def _is_same_url(text: str, href: str) -> bool:
    """True when link text is just the URL (bare URL output is cleaner)."""
    t, h = text.strip(), href.strip()
    return t == h or t == h.rstrip("/") or h.rstrip("/") == t.rstrip("/")


class _HTMLToMarkdown(HTMLParser):
    """Tiny HTML→Markdown converter for Mastodon status content.

    Handles ``<p>`` / ``<br>`` / ``<a href>`` (Mastodon splits link text into
    ``span.invisible`` + ``span.ellipsis`` spans; the concatenated text equals
    the URL, so the clean href is emitted) and decodes entities via
    ``convert_charrefs``. Unknown tags are transparent.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._links: list[tuple[int, str]] = []

    def _text_so_far(self) -> str:
        return "".join(self.out)

    def _paragraph_break(self) -> None:
        current = self._text_so_far()
        if current.strip() and not current.endswith("\n\n"):
            self.out.append("\n\n")

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "p":
            self._paragraph_break()
        elif tag == "br":
            self.out.append("\n")
        elif tag == "a":
            href = ""
            for key, value in attrs:
                if key.lower() == "href" and value:
                    href = value
                    break
            self._links.append((len(self.out), href))

    def handle_startendtag(self, tag, attrs):
        if tag.lower() == "br":
            self.out.append("\n")
        else:
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == "p":
            self._paragraph_break()
        elif tag == "a" and self._links:
            start, href = self._links.pop()
            inner = "".join(self.out[start:]).strip()
            del self.out[start:]
            if not href:
                self.out.append(inner)
            elif not inner or _is_same_url(inner, href):
                self.out.append(href)
            else:
                self.out.append(f"[{inner}]({href})")

    def handle_data(self, data):
        self.out.append(data)


def html_to_markdown(content: str) -> str:
    """Convert a Mastodon ``content`` HTML fragment into Moment Markdown.

    Strips zero-width spaces (Mastodon renders blank lines as
    ``<br />\\u200b<br />``), collapses runs of blank lines, and maps known
    custom-emoji shortcodes to unicode (unknown shortcodes stay verbatim).
    """
    parser = _HTMLToMarkdown()
    parser.feed(content or "")
    parser.close()
    text = "".join(parser.out)
    text = text.replace("\u200b", "").replace("\xa0", " ")
    text = _EMOJI_RE.sub(lambda m: EMOJI_MAP.get(m.group(1), m.group(0)), text)
    lines = [line.rstrip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ---------------------------------------------------------------------------
# frontmatter ``source`` scan (idempotency)
# ---------------------------------------------------------------------------


def scan_synced_ids(moments_dir: Path) -> set[str]:
    """Status ids already present in ``docs/moments/**`` frontmatter ``source:``.

    Deliberately loose (line-based scan of the frontmatter block, no YAML
    parse) so a hand-formatted or slightly broken file still counts.
    """
    ids: set[str] = set()
    if not moments_dir.is_dir():
        return ids
    for md in moments_dir.rglob("*.md"):
        try:
            with md.open(encoding="utf-8") as fh:
                head = fh.read(4096)
        except OSError:
            continue
        text = head.lstrip()
        if not text.startswith("---"):
            continue
        end = text.find("---", 3)
        frontmatter = text[3:end] if end != -1 else text[3:]
        for line in frontmatter.splitlines():
            match = _SOURCE_LINE_RE.match(line.strip())
            if match:
                sid = extract_status_id(match.group(1))
                if sid:
                    ids.add(sid)
    return ids


# ---------------------------------------------------------------------------
# filtering
# ---------------------------------------------------------------------------


def filter_status(
    status: dict,
    *,
    since: datetime | None,
    synced_ids: set[str],
    cfg: dict,
    include_replies: bool,
    force: bool = False,
) -> str | None:
    """Return a skip reason label, or ``None`` when the status should sync.

    Labels: invalid / skip-setting / reblog / reply / non-public / neodb /
    synced / before-since / empty. Overrides ``skip: false`` exempts the
    content filters (reblog/reply/neodb); ``skip: true`` or the config
    ``skip`` list always skips.
    """
    sid = str(status.get("id") or "")
    if not sid:
        return "invalid"
    if sid in set(cfg.get("skip") or []):
        return "skip-setting"
    override = (cfg.get("overrides") or {}).get(sid) or {}
    if override.get("skip") is True:
        return "skip-setting"
    exempt = override.get("skip") is False  # force-include past content filters
    if status.get("reblog") is not None and not exempt:
        return "reblog"
    if status.get("in_reply_to_id") is not None and not include_replies and not exempt:
        return "reply"
    if (status.get("visibility") or "") != "public":
        return "non-public"
    if not exempt and _NEODB_RE.search(status.get("content") or ""):
        return "neodb"
    if sid in synced_ids and not force:
        return "synced"
    if since is not None and status_datetime(status) < since:
        return "before-since"
    attachments = [a for a in status.get("media_attachments") or [] if isinstance(a, dict)]
    has_supported_media = any(str(a.get("type") or "") in _MEDIA_TYPES for a in attachments)
    if not has_supported_media and not override.get("text"):
        if not html_to_markdown(status.get("content") or ""):
            return "empty"
    return None


# ---------------------------------------------------------------------------
# media download
# ---------------------------------------------------------------------------


def _media_suffix(url: str, kind: str) -> str:
    parsed = urlparse(url)
    path = parsed.path if parsed.scheme in ("http", "https") else url
    suffix = Path(path).suffix.lower()
    if suffix and re.fullmatch(r"\.[a-z0-9]{1,5}", suffix):
        return suffix
    return ".jpg" if kind == "image" else ".mp4"


def download_media(
    status: dict,
    dest_dir: Path,
    *,
    client: MastodonClient | None,
    fixture_dir: Path | None = None,
) -> tuple[list[tuple[Path, str]], list[Path], list[str]]:
    """Download a status's attachments into *dest_dir*.

    Returns ``(images, videos, warnings)`` where images are ``(path, alt)``
    pairs. Raises ``SyncError`` when any supported attachment cannot be
    fetched (the caller then leaves the moment unwritten so the next run
    retries).
    """
    images: list[tuple[Path, str]] = []
    videos: list[Path] = []
    warnings: list[str] = []
    dest_dir.mkdir(parents=True, exist_ok=True)
    for index, att in enumerate(status.get("media_attachments") or []):
        if not isinstance(att, dict):
            continue
        kind = str(att.get("type") or "")
        url = str(att.get("url") or "")
        if kind == "image":
            target = "image"
        elif kind in ("video", "gifv"):
            target = "video"
        else:
            warnings.append(f"unsupported media type {kind or '?'} skipped")
            continue
        if not url:
            raise SyncError("media attachment has no url")
        name = f"{index}{_media_suffix(url, target)}"
        dest = dest_dir / name
        if url.startswith(("http://", "https://")):
            if client is None:
                raise SyncError(f"no HTTP client for media url {url}")
            dest.write_bytes(client.download(url))
        else:
            if fixture_dir is None:
                raise SyncError(f"unsupported media url {url}")
            src = Path(url) if Path(url).is_absolute() else (fixture_dir / url)
            if not src.is_file():
                raise SyncError(f"fixture media file not found: {url}")
            shutil.copy2(src, dest)
        if target == "image":
            alt = str(att.get("description") or "")
            alt = _CAPTION_UNSAFE_RE.sub(" ", alt).strip()
            images.append((dest, alt))
        else:
            videos.append(dest)
    return images, videos, warnings


# ---------------------------------------------------------------------------
# writing one moment through create_moment.py
# ---------------------------------------------------------------------------


def run_create_moment(cmd: list[str]) -> subprocess.CompletedProcess:
    """Invoke create_moment.py (captured output; wrapper for tests)."""
    return subprocess.run(cmd, capture_output=True, text=True)


_CREATED_RE = re.compile(r"^Created:\s*(.+)$", re.MULTILINE)


def _parse_created_path(stdout: str) -> Path | None:
    """Pull the created file path from create_moment's stdout."""
    match = _CREATED_RE.search(stdout or "")
    return Path(match.group(1).strip()) if match else None


def process_status(
    status: dict,
    *,
    args,
    cfg: dict,
    client: MastodonClient | None,
    fixture_dir: Path | None,
    moments_dir: Path,
    tmp_root: Path,
) -> None:
    """Convert + write one status (raises SyncError on failure)."""
    sid = str(status.get("id") or "")
    url = status_source_url(status)
    dt_local = status_datetime(status).astimezone(LOCAL_TZ)
    override = (cfg.get("overrides") or {}).get(sid) or {}

    body = override.get("text") if isinstance(override.get("text"), str) else None
    if body is None:
        body = html_to_markdown(status.get("content") or "")
    if args.with_source_link and url:
        body = f"{body}\n\n{url}".strip() if body else url

    tags = override.get("tags") if isinstance(override.get("tags"), list) else None
    if tags is None:
        tags = status_tags(status)

    images: list[tuple[Path, str]] = []
    videos: list[Path] = []
    warnings: list[str] = []
    tmp_dir = tmp_root / sid
    created_path: Path | None = None
    try:
        if not args.skip_media and (status.get("media_attachments") or []):
            images, videos, warnings = download_media(
                status, tmp_dir, client=client, fixture_dir=fixture_dir
            )
        for warning in warnings:
            print(f"  note [{sid}]: {warning}")

        cmd = [
            sys.executable,
            str(CREATE_MOMENT),
            "--dir",
            str(moments_dir),
            "--time",
            dt_local.strftime("%Y-%m-%d %H:%M"),
            "--draft",
            "--no-editor",
            "--source",
            url,
            "--filename-prefix",
            FILENAME_PREFIX,
            "--suffix",
        ]
        if args.no_upload:
            cmd.append("--no-upload")
        if tags:
            cmd.extend(["--tags", ",".join(str(t) for t in tags)])
        for key in ("place", "region", "crs"):
            if override.get(key) not in (None, ""):
                cmd.extend([f"--{key}", str(override[key])])
        if override.get("lng") is not None and override.get("lat") is not None:
            cmd.extend(["--lng", str(override["lng"]), "--lat", str(override["lat"])])
        for path, alt in images:
            cmd.extend(["--image", f"{path}|{alt}" if alt else str(path)])
        for path in videos:
            cmd.extend(["--video", str(path)])
        cmd.extend(["--", body])

        proc = run_create_moment(cmd)
        created_path = _parse_created_path(proc.stdout)
        if proc.returncode != 0:
            # create_moment may have written the moment (e.g. all images
            # failed) before returning 1 — remove it so the item is retried
            # on the next run instead of staying half-baked.
            if created_path is not None:
                created_path.unlink(missing_ok=True)
            # stdout/stderr from create_moment is deliberately not forwarded
            # (it may talk about bucket upload details); keep the failure
            # message local to the sync result.
            raise SyncError(f"could not write moment (create_moment exit {proc.returncode})")
        # rc 0 can still hide partial media loss (a conversion failure only
        # logs [SKIP]) — verify every expected media link made it in.
        if created_path is None or not created_path.is_file():
            raise SyncError("create_moment succeeded but the moment file is missing")
        written = created_path.read_text(encoding="utf-8")
        if written.count("![") < len(images) or written.count("moment-video-wrap") < len(videos):
            created_path.unlink(missing_ok=True)
            raise SyncError("moment written without all media (conversion failed)")
    except OSError as exc:
        if created_path is not None:
            created_path.unlink(missing_ok=True)
        raise SyncError(f"local media/write error: {exc}") from exc
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def load_fixture(path: Path) -> list[dict]:
    """Load offline test data: one API status JSON (or a list of them)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SyncError(f"cannot read fixture {path}: {exc}") from exc
    if isinstance(data, dict):
        return [data]
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    raise SyncError(f"fixture must be a status object or list: {path}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Sync Mastodon posts (o3o.ca/@xiongjia) into docs/moments "
            "(dry-run by default; pass --confirm to write)"
        )
    )
    parser.add_argument(
        "--since",
        metavar="DATETIME",
        help=(
            "start time (second precision allowed): 'YYYY-MM-DD', "
            "'YYYY-MM-DD HH:MM[:SS]' or ISO 8601; saved to the settings file "
            "(naive values use Asia/Shanghai)"
        ),
    )
    parser.add_argument("--limit", type=int, help="process at most N new statuses")
    parser.add_argument(
        "--only", metavar="STATUS_ID", help="sync just this status (bypasses --since)"
    )
    parser.add_argument(
        "--confirm", action="store_true", help="actually download media and write moments"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="do not skip statuses already present in moment frontmatter (never overwrites)",
    )
    parser.add_argument(
        "--no-upload",
        action="store_true",
        help="stage media locally only (no bucket upload; passed to create_moment)",
    )
    parser.add_argument(
        "--dir", default=DEFAULT_DIR, help=f"moment output directory (default: {DEFAULT_DIR})"
    )
    parser.add_argument(
        "--fixture",
        metavar="PATH",
        help="offline test data: saved API status JSON (skips network/since)",
    )
    parser.add_argument(
        "--config",
        metavar="PATH",
        help=f"settings file (default: {DEFAULT_CONFIG.relative_to(REPO_ROOT)})",
    )
    parser.add_argument(
        "--cache-dir",
        metavar="PATH",
        help=(f"media download tmp dir (default: {DEFAULT_CACHE_DIR.relative_to(REPO_ROOT)})"),
    )
    parser.add_argument(
        "--include-replies", action="store_true", help="also sync replies (default: skip)"
    )
    parser.add_argument(
        "--skip-media", action="store_true", help="write text only, no media downloads"
    )
    parser.add_argument(
        "--skip-id",
        action="append",
        metavar="STATUS_ID",
        help="persistently skip this status id (saved to the settings file)",
    )
    parser.add_argument(
        "--with-source-link",
        action="store_true",
        help="append the original post URL to the moment body",
    )
    parser.add_argument("--proxy", metavar="URL", help="proxy URL (overrides .env / defaults)")
    parser.add_argument("--no-proxy", action="store_true", help="connect without a proxy")
    return parser


def _print_summary(created: int, failed: int, skips: dict[str, int], *, dry_run: bool) -> None:
    total_skipped = sum(skips.values())
    details = ", ".join(f"{label} {count}" for label, count in sorted(skips.items()))
    verb = "would create" if dry_run else "created"
    line = f"{verb} {created} / skipped {total_skipped} / failed {failed}"
    if details:
        line += f" ({details})"
    print(line)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.no_proxy and args.proxy:
        parser.error("--proxy and --no-proxy are mutually exclusive")
    load_env_files()

    config_path = Path(args.config).expanduser() if args.config else DEFAULT_CONFIG
    try:
        cfg = load_config(config_path)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"error: cannot read config {config_path}: {exc}", file=sys.stderr)
        return 2

    since: datetime | None
    if args.since is not None:
        try:
            since = parse_since(args.since)
        except ValueError as exc:
            print(f"error: invalid --since {args.since!r}: {exc}", file=sys.stderr)
            return 2
        cfg["since"] = since.isoformat(timespec="seconds")
        try:
            save_config(config_path, cfg)
        except OSError as exc:
            print(f"error: cannot write config {config_path}: {exc}", file=sys.stderr)
            return 2
    else:
        try:
            since = coerce_since(cfg.get("since"))
        except ValueError as exc:
            print(f"error: invalid since in {config_path}: {exc}", file=sys.stderr)
            return 2

    if args.skip_id:
        skip_list = list(cfg.get("skip") or [])
        for sid in args.skip_id:
            sid = str(sid).strip()
            if sid and sid not in skip_list:
                skip_list.append(sid)
        cfg["skip"] = skip_list
        try:
            save_config(config_path, cfg)
        except OSError as exc:
            print(f"error: cannot write config {config_path}: {exc}", file=sys.stderr)
            return 2
        if since is None and not args.fixture and not args.only:
            print(f"saved skip list to {config_path}")
            return 0

    if since is None and not args.fixture and not args.only:
        print(
            "error: start time is not set. Run once:\n"
            '  uv run poe sync-mastodon --since "2027-01-01 00:00:00"',
            file=sys.stderr,
        )
        return 2

    moments_dir = Path(args.dir)
    synced_ids = scan_synced_ids(moments_dir)

    statuses: list[dict]
    effective_since: datetime | None = since
    fixture_dir: Path | None = None
    client: MastodonClient | None = None
    try:
        if args.fixture:
            fixture_path = Path(args.fixture).expanduser()
            fixture_dir = fixture_path.parent
            statuses = load_fixture(fixture_path)
            effective_since = None  # offline test data bypasses the time window
        else:
            proxy = resolve_proxy(args.proxy, args.no_proxy)
            client = MastodonClient(proxy)
            if args.only:
                statuses = [client.fetch_status(str(args.only))]
                effective_since = None  # explicit single-status retry bypasses since
            else:
                if since is None:  # defensive: the guard above requires --since
                    raise SyncError("start time is not set")
                account_id = client.lookup_account_id(ACCT)
                print(
                    f"since: {since.isoformat(timespec='seconds')} "
                    f"(UTC {since.astimezone(timezone.utc).isoformat(timespec='seconds')})"
                )
                statuses = client.fetch_statuses(account_id, since)

        skips: dict[str, int] = {}
        kept: list[dict] = []
        for status in statuses:
            reason = filter_status(
                status,
                since=effective_since,
                synced_ids=synced_ids,
                cfg=cfg,
                include_replies=args.include_replies,
                force=args.force,
            )
            if reason:
                skips[reason] = skips.get(reason, 0) + 1
            else:
                kept.append(status)
        if args.limit is not None:
            kept = kept[: max(args.limit, 0)]

        tmp_root = Path(args.cache_dir).expanduser() if args.cache_dir else DEFAULT_CACHE_DIR
        created = 0
        failed = 0
        for status in kept:
            sid = str(status.get("id") or "")
            url = status_source_url(status)
            when = status_datetime(status).astimezone(LOCAL_TZ).strftime("%Y-%m-%d %H:%M")
            if not args.confirm:
                print(f"[would create] {sid} {when} {url}")
                created += 1
                continue
            try:
                process_status(
                    status,
                    args=args,
                    cfg=cfg,
                    client=client,
                    fixture_dir=fixture_dir,
                    moments_dir=moments_dir,
                    tmp_root=tmp_root,
                )
            except SyncError as exc:
                failed += 1
                # never mention R2 / PR here: report the local outcome only
                print(
                    f"[fail] {sid} {url}: {exc}; moment not written, will retry next run",
                    file=sys.stderr,
                )
            else:
                created += 1
                print(f"[created] {sid} {when} {url}")

        _print_summary(created, failed, skips, dry_run=not args.confirm)
        return 0 if failed == 0 else 1
    except SyncError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        if client is not None:
            client.close()


if __name__ == "__main__":
    raise SystemExit(main())
