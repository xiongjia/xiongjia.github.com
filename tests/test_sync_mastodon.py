"""Unit/integration tests for scripts/sync_mastodon.py (no network).

Covers: HTML→Markdown + emoji mapping, source id extraction/scanning, since
parsing/persistence, proxy resolution, filtering, retry, fixture end-to-end
(the real 2025 status used as test data) and the failure message wording.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from scripts import sync_mastodon as sm

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "mastodon" / "status_114085502080393845.json"
LOCAL_TZ = timezone(timedelta(hours=8))


@pytest.fixture()
def fixture_status() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _status(**overrides) -> dict:
    base = {
        "id": "100",
        "created_at": "2027-01-02T03:04:05.000Z",
        "url": "https://o3o.ca/@xiongjia/100",
        "visibility": "public",
        "reblog": None,
        "in_reply_to_id": None,
        "content": "<p>hello</p>",
        "tags": [],
        "emojis": [],
        "media_attachments": [],
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# HTML → Markdown
# ---------------------------------------------------------------------------


def test_html_to_markdown_fixture_content(fixture_status):
    """The saved real status converts to two lines, no zero-width chars."""
    assert sm.html_to_markdown(fixture_status["content"]) == (
        "Skype is retiring in May 2025\n\nMSN -> Skype 好多人再也找不回来了"
    )


def test_html_to_markdown_links_and_emoji():
    html = (
        '<p>看 <a href="https://neodb.social/movie/xyz" target="_blank">'
        '<span class="invisible">https://</span>'
        '<span class="ellipsis">neodb.social/movie/xyz</span></a> '
        ":star_solid: :star_half: :star_empty: :unknown_emoji:</p>"
    )
    out = sm.html_to_markdown(html)
    assert out == ("看 https://neodb.social/movie/xyz ★ ✩ ☆ :unknown_emoji:")


def test_html_to_markdown_anchor_with_label():
    out = sm.html_to_markdown('<p><a href="https://example.com/x">site</a></p>')
    assert out == "[site](https://example.com/x)"


def test_html_to_markdown_entities_and_zwsp():
    out = sm.html_to_markdown("<p>a &amp; b<br />\u200b<br />\u200bc</p>")
    assert out == "a & b\n\nc"


# ---------------------------------------------------------------------------
# source id extraction + frontmatter scan
# ---------------------------------------------------------------------------


def test_extract_status_id_variants():
    assert sm.extract_status_id("123456") == "123456"
    assert sm.extract_status_id("https://o3o.ca/@xiongjia/114085502080393845") == (
        "114085502080393845"
    )
    assert sm.extract_status_id('"https://o3o.ca/users/xiongjia/statuses/555/"') == "555"
    assert sm.extract_status_id("https://o3o.ca/@xiongjia/666?ref=x#frag") == "666"
    assert sm.extract_status_id("not-a-status-url") is None


def test_scan_synced_ids_loose_scan(tmp_path):
    month = tmp_path / "2025-03"
    month.mkdir()
    (month / "mastodon-01-1323.md").write_text(
        '---\ndate: 2025-03-01 13:23\nsource: "https://o3o.ca/@xiongjia/111"\n---\n\nhi\n',
        encoding="utf-8",
    )
    (month / "mastodon-02-1000.md").write_text(
        "---\ndate: 2025-03-02 10:00\nsource: https://o3o.ca/users/xiongjia/statuses/222\n---\n\nx\n",
        encoding="utf-8",
    )
    # broken frontmatter (no closing ---) still counts via loose scan
    (month / "broken.md").write_text(
        "---\nsource: https://o3o.ca/@xiongjia/333\n", encoding="utf-8"
    )
    # no frontmatter → ignored
    (month / "plain.md").write_text("source: https://o3o.ca/@xiongjia/444\n", encoding="utf-8")

    assert sm.scan_synced_ids(tmp_path) == {"111", "222", "333"}


# ---------------------------------------------------------------------------
# since parsing / config persistence
# ---------------------------------------------------------------------------


def test_parse_since_second_precision_and_tz():
    assert sm.parse_since("2027-01-01") == datetime(2027, 1, 1, tzinfo=LOCAL_TZ)
    assert sm.parse_since("2027-01-01 00:00:05") == datetime(2027, 1, 1, 0, 0, 5, tzinfo=LOCAL_TZ)
    assert sm.parse_since("2027-01-01T00:00:05Z") == datetime(
        2027, 1, 1, 0, 0, 5, tzinfo=timezone.utc
    )
    assert sm.parse_since("2027-01-01T08:00:05+08:00").utcoffset() == timedelta(hours=8)
    with pytest.raises(ValueError):
        sm.parse_since("not-a-date")


def test_coerce_since_handles_yaml_types():
    naive = datetime(2027, 1, 1, 0, 0, 5)
    assert sm.coerce_since(naive) == naive.replace(tzinfo=LOCAL_TZ)
    assert sm.coerce_since(sm.parse_since("2027-01-01").date()) == datetime(
        2027, 1, 1, tzinfo=LOCAL_TZ
    )
    assert sm.coerce_since(None) is None


def test_since_persisted_to_config_without_network(tmp_path, capsys):
    cfg = tmp_path / "cfg.yml"
    rc = sm.main(
        [
            "--since",
            "2027-01-01 00:00:05",
            "--config",
            str(cfg),
            "--fixture",
            str(FIXTURE),
            "--dir",
            str(tmp_path / "moments"),
        ]
    )
    assert rc == 0
    data = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    assert data["since"] == "2027-01-01T00:00:05+08:00"
    assert sm.coerce_since(data["since"]) == datetime(2027, 1, 1, 0, 0, 5, tzinfo=LOCAL_TZ)
    # second run without --since reuses the saved value
    assert (
        sm.main(["--config", str(cfg), "--fixture", str(FIXTURE), "--dir", str(tmp_path / "m")])
        == 0
    )


def test_missing_since_errors_with_hint(tmp_path, capsys):
    rc = sm.main(["--config", str(tmp_path / "cfg.yml")])
    assert rc == 2
    err = capsys.readouterr().err
    assert "--since" in err


def test_skip_id_persists_without_network_or_since(tmp_path, capsys):
    cfg = tmp_path / "cfg.yml"
    rc = sm.main(["--skip-id", "999", "--config", str(cfg)])
    assert rc == 0
    data = yaml.safe_load(cfg.read_text(encoding="utf-8"))
    assert data["skip"] == ["999"]


# ---------------------------------------------------------------------------
# proxy resolution
# ---------------------------------------------------------------------------


def test_resolve_proxy_precedence(monkeypatch):
    for key in (*sm.PROXY_ENV_ORDER, "http_proxy", "HTTP_PROXY"):
        monkeypatch.delenv(key, raising=False)
    assert sm.resolve_proxy() == sm.DEFAULT_PROXY
    monkeypatch.setenv("https_proxy", "http://proxy-a:1")
    assert sm.resolve_proxy() == "http://proxy-a:1"
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy-b:2")
    assert sm.resolve_proxy() == "http://proxy-a:1"
    monkeypatch.setenv("MASTODON_PROXY", "http://proxy-c:3")
    assert sm.resolve_proxy() == "http://proxy-c:3"
    assert sm.resolve_proxy(cli_proxy="http://cli:4") == "http://cli:4"
    assert sm.resolve_proxy(no_proxy=True) is None


# ---------------------------------------------------------------------------
# filtering
# ---------------------------------------------------------------------------


def test_filter_status_rules():
    synced = {"200"}
    kwargs = {
        "since": None,
        "synced_ids": synced,
        "cfg": {"skip": [], "overrides": {}},
        "include_replies": False,
    }
    assert sm.filter_status(_status(), **kwargs) is None
    assert sm.filter_status(_status(reblog={"id": "1"}), **kwargs) == "reblog"
    assert sm.filter_status(_status(in_reply_to_id="1"), **kwargs) == "reply"
    assert (
        sm.filter_status(_status(in_reply_to_id="1"), **{**kwargs, "include_replies": True}) is None
    )
    assert sm.filter_status(_status(visibility="unlisted"), **kwargs) == "non-public"
    assert (
        sm.filter_status(
            _status(content='<p>看过 <a href="https://neodb.social/movie/x">x</a></p>'),
            **kwargs,
        )
        == "neodb"
    )
    assert sm.filter_status(_status(id="200"), **kwargs) == "synced"
    assert sm.filter_status(_status(id="200"), **{**kwargs, "force": True}) is None
    assert (
        sm.filter_status(
            _status(created_at="2026-12-31T15:00:00Z"),
            **{**kwargs, "since": sm.parse_since("2027-01-01 00:00:00")},
        )
        == "before-since"
    )
    assert sm.filter_status(_status(content="<p></p>"), **kwargs) == "empty"
    audio_only = _status(content="<p></p>", media_attachments=[{"type": "audio", "url": "a.mp3"}])
    assert sm.filter_status(audio_only, **kwargs) == "empty"


def test_filter_status_overrides():
    neodb = _status(id="300", content='<p><a href="https://neodb.social/x">x</a></p>')
    cfg = {"skip": [], "overrides": {"300": {"skip": False}}}
    assert (
        sm.filter_status(neodb, since=None, synced_ids=set(), cfg=cfg, include_replies=False)
        is None
    )
    cfg_skip = {"skip": ["300"], "overrides": {}}
    assert (
        sm.filter_status(
            _status(id="300"), since=None, synced_ids=set(), cfg=cfg_skip, include_replies=False
        )
        == "skip-setting"
    )
    cfg_ov = {"skip": [], "overrides": {"300": {"skip": True}}}
    assert (
        sm.filter_status(
            _status(id="300"), since=None, synced_ids=set(), cfg=cfg_ov, include_replies=False
        )
        == "skip-setting"
    )


# ---------------------------------------------------------------------------
# retry
# ---------------------------------------------------------------------------


class _Resp:
    def __init__(self, status_code: int, content: bytes = b"", headers=None):
        self.status_code = status_code
        self.content = content
        self.headers = headers or {}


class _FakeHTTP:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def get(self, *_args, **_kwargs):
        self.calls += 1
        item = self.responses[min(self.calls - 1, len(self.responses) - 1)]
        if isinstance(item, Exception):
            raise item
        return item


def test_download_retries_then_succeeds(monkeypatch):
    monkeypatch.setattr(sm.time, "sleep", lambda _s: None)
    client = object.__new__(sm.MastodonClient)
    client._client = _FakeHTTP([_Resp(503), sm.httpx.ConnectError("boom"), _Resp(200, b"data")])
    assert client.download("https://cdn.o3o.ca/x.jpg") == b"data"
    assert client._client.calls == 3


def test_retry_delay_honors_retry_after():
    assert sm._retry_delay(_Resp(429, headers={"Retry-After": "7"}), 1) == 7.0
    assert sm._retry_delay(_Resp(429, headers={"Retry-After": "junk"}), 2) == 2.0
    assert sm._retry_delay(_Resp(503), 3) == 4.0


def test_download_gives_up_after_retries(monkeypatch):
    monkeypatch.setattr(sm.time, "sleep", lambda _s: None)
    client = object.__new__(sm.MastodonClient)
    client._client = _FakeHTTP([_Resp(500)])
    with pytest.raises(sm.SyncError, match="download failed"):
        client.download("https://cdn.o3o.ca/x.jpg")
    assert client._client.calls == 3


# ---------------------------------------------------------------------------
# fixture end-to-end (the real 2025 status)
# ---------------------------------------------------------------------------


def test_fixture_e2e_and_rerun_is_noop(tmp_path, capsys):
    moments = tmp_path / "moments"
    cfg = tmp_path / "cfg.yml"
    args = [
        "--fixture",
        str(FIXTURE),
        "--dir",
        str(moments),
        "--no-upload",
        "--config",
        str(cfg),
    ]
    assert sm.main([*args, "--confirm"]) == 0
    capsys.readouterr()

    files = sorted(moments.rglob("*.md"))
    assert [p.relative_to(moments).as_posix() for p in files] == ["2025-03/mastodon-01-1323.md"]
    text = files[0].read_text(encoding="utf-8")
    frontmatter = yaml.safe_load(text.split("---", 2)[1])
    assert frontmatter["date"] == "2025-03-01 13:23"
    assert frontmatter["source"] == "https://o3o.ca/@xiongjia/114085502080393845"
    assert frontmatter["tags"] == ["general"]
    assert frontmatter["draft"] is True
    assert "Skype is retiring in May 2025" in text
    assert "MSN -> Skype 好多人再也找不回来了" in text
    assert "\u200b" not in text

    # second run: same source → skipped, no new file
    assert sm.main([*args, "--confirm"]) == 0
    out = capsys.readouterr().out
    assert "created 0 / skipped 1 / failed 0 (synced 1)" in out
    assert len(list(moments.rglob("*.md"))) == 1


def test_fixture_overrides_end_to_end(tmp_path, capsys):
    cfg = tmp_path / "cfg.yml"
    cfg.write_text(
        yaml.safe_dump(
            {
                "overrides": {
                    "114085502080393845": {
                        "place": "上海",
                        "lng": 121.4737,
                        "lat": 31.2304,
                        "crs": "gcj02",
                        "region": "shanghai",
                        "tags": ["life", "food"],
                        "text": "Custom body overrides the converted content",
                    }
                }
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    moments = tmp_path / "moments"
    rc = sm.main(
        [
            "--fixture",
            str(FIXTURE),
            "--dir",
            str(moments),
            "--no-upload",
            "--confirm",
            "--config",
            str(cfg),
        ]
    )
    assert rc == 0
    capsys.readouterr()
    path = moments / "2025-03" / "mastodon-01-1323.md"
    fm = yaml.safe_load(path.read_text(encoding="utf-8").split("---", 2)[1])
    body = path.read_text(encoding="utf-8").split("---", 2)[2].strip()
    assert fm["place"] == "上海"
    assert fm["region"] == "shanghai"
    assert fm["tags"] == ["general", "life", "food"]
    assert abs(float(fm["lng"]) - 121.4737) > 0.001  # gcj02 → wgs84 converted
    assert body == "Custom body overrides the converted content"


def test_fixture_two_statuses_same_minute_get_suffix(tmp_path, capsys):
    base = json.loads(FIXTURE.read_text(encoding="utf-8"))
    second = dict(base)
    second["id"] = "114085502080393846"
    second["url"] = "https://o3o.ca/@xiongjia/114085502080393846"
    second["created_at"] = "2025-03-01T05:23:59.000Z"
    second["content"] = "<p>second same-minute post</p>"
    fixture_list = tmp_path / "list.json"
    fixture_list.write_text(json.dumps([base, second], ensure_ascii=False), encoding="utf-8")
    moments = tmp_path / "moments"
    rc = sm.main(
        [
            "--fixture",
            str(fixture_list),
            "--dir",
            str(moments),
            "--no-upload",
            "--confirm",
            "--config",
            str(tmp_path / "cfg.yml"),
        ]
    )
    assert rc == 0
    capsys.readouterr()
    files = sorted(p.name for p in (moments / "2025-03").glob("*.md"))
    assert files == ["mastodon-01-1323-2.md", "mastodon-01-1323.md"]
    sources = {
        yaml.safe_load(p.read_text(encoding="utf-8").split("---", 2)[1])["source"]
        for p in (moments / "2025-03").glob("*.md")
    }
    assert sources == {
        "https://o3o.ca/@xiongjia/114085502080393845",
        "https://o3o.ca/@xiongjia/114085502080393846",
    }


def test_only_bypasses_since_without_lookup(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("MASTODON_PROXY", "http://unused")
    status = json.loads(FIXTURE.read_text(encoding="utf-8"))

    class _FakeClient:
        def __init__(self, _proxy):
            self.closed = False

        def fetch_status(self, sid):
            assert sid == "114085502080393845"
            return status

        def lookup_account_id(self, *_args):  # must not be called for --only
            raise AssertionError("lookup_account_id should not be called")

        def close(self):
            self.closed = True

    monkeypatch.setattr(sm, "MastodonClient", _FakeClient)
    moments = tmp_path / "moments"
    rc = sm.main(
        [
            "--only",
            "114085502080393845",
            "--dir",
            str(moments),
            "--no-upload",
            "--confirm",
            "--config",
            str(tmp_path / "cfg.yml"),
        ]
    )
    assert rc == 0
    capsys.readouterr()
    assert (moments / "2025-03" / "mastodon-01-1323.md").is_file()


def test_fixture_dry_run_writes_nothing(tmp_path, capsys):
    moments = tmp_path / "moments"
    rc = sm.main(
        [
            "--fixture",
            str(FIXTURE),
            "--dir",
            str(moments),
            "--config",
            str(tmp_path / "cfg.yml"),
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "[would create] 114085502080393845" in out
    assert not moments.exists()


def test_failure_message_has_no_r2_or_pr(tmp_path, monkeypatch, capsys):
    class _Proc:
        returncode = 1
        stdout = "uploading to R2 bucket via rclone — will open a PR"
        stderr = "rclone upload failed (R2)"

    monkeypatch.setattr(sm, "run_create_moment", lambda _cmd: _Proc())
    rc = sm.main(
        [
            "--fixture",
            str(FIXTURE),
            "--dir",
            str(tmp_path / "moments"),
            "--confirm",
            "--config",
            str(tmp_path / "cfg.yml"),
        ]
    )
    assert rc == 1
    captured = capsys.readouterr()
    err = captured.err
    assert "[fail] 114085502080393845" in err
    assert "not written" in err
    assert "R2" not in captured.out + captured.err
    assert "PR" not in captured.out + captured.err
    assert "rclone" not in captured.out + captured.err
    assert not list((tmp_path / "moments").rglob("*.md"))


def test_failed_create_moment_removes_created_file(tmp_path, monkeypatch, capsys):
    """If create_moment wrote a file then exited 1, sync removes it."""
    moments = tmp_path / "moments"
    written = moments / "2025-03" / "mastodon-01-1323.md"

    def _fake_run(_cmd):
        written.parent.mkdir(parents=True, exist_ok=True)
        written.write_text("---\ndraft: true\n---\n", encoding="utf-8")

        class _Proc:
            returncode = 1
            stdout = f"Created: {written}\n"
            stderr = "all images failed"

        return _Proc()

    monkeypatch.setattr(sm, "run_create_moment", _fake_run)
    rc = sm.main(
        [
            "--fixture",
            str(FIXTURE),
            "--dir",
            str(moments),
            "--confirm",
            "--config",
            str(tmp_path / "cfg.yml"),
        ]
    )
    assert rc == 1
    capsys.readouterr()
    assert not written.exists()


def test_partial_media_loss_is_treated_as_failure(tmp_path, monkeypatch):
    """rc 0 but a missing media link → file removed + SyncError."""
    from argparse import Namespace

    moments = tmp_path / "moments"

    def _fake_run(_cmd):
        created = moments / "2025-03" / "mastodon-01-1323.md"
        created.parent.mkdir(parents=True, exist_ok=True)
        created.write_text("---\ndate: 2025-03-01 13:23\n---\n\nbody only\n", encoding="utf-8")

        class _Proc:
            returncode = 0
            stdout = f"Created: {created}\n"
            stderr = "[SKIP] conversion failed"

        return _Proc()

    monkeypatch.setattr(sm, "run_create_moment", _fake_run)
    status = json.loads(FIXTURE.read_text(encoding="utf-8"))
    status["media_attachments"] = [{"type": "image", "url": "missing.jpg"}]
    media_dir = tmp_path / "fixture"
    media_dir.mkdir()
    (media_dir / "missing.jpg").write_bytes(b"jpgbytes")
    args = Namespace(skip_media=False, no_upload=True, with_source_link=False)
    with pytest.raises(sm.SyncError, match="without all media"):
        sm.process_status(
            status,
            args=args,
            cfg={"skip": [], "overrides": {}},
            client=None,
            fixture_dir=media_dir,
            moments_dir=moments,
            tmp_root=tmp_path / "cache",
        )
    assert not list(moments.rglob("*.md"))


def test_fixture_media_local_file(tmp_path):
    """Fixture media references are resolved relative to the fixture dir."""
    media_dir = tmp_path / "fixture"
    media_dir.mkdir()
    (media_dir / "pic.png").write_bytes(b"\x89PNG fake")
    status = _status(
        media_attachments=[
            {
                "type": "image",
                "url": "pic.png",
                "description": "a photo\nwith newline",
            }
        ]
    )
    images, videos, warnings = sm.download_media(
        status, tmp_path / "out", client=None, fixture_dir=media_dir
    )
    assert videos == [] and warnings == []
    assert len(images) == 1
    path, alt = images[0]
    assert path.read_bytes() == b"\x89PNG fake"
    assert alt == "a photo with newline"


def test_fixture_media_missing_raises(tmp_path):
    status = _status(media_attachments=[{"type": "image", "url": "nope.png"}])
    with pytest.raises(sm.SyncError, match="fixture media file not found"):
        sm.download_media(status, tmp_path / "out", client=None, fixture_dir=tmp_path)


def test_download_media_unsupported_type_warns(tmp_path):
    status = _status(media_attachments=[{"type": "audio", "url": "x.mp3"}])
    images, videos, warnings = sm.download_media(
        status, tmp_path / "out", client=None, fixture_dir=tmp_path
    )
    assert images == [] and videos == []
    assert warnings and "unsupported media type audio" in warnings[0]
