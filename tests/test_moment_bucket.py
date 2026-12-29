"""Moment plugin × bucket rewrite integration tests.

Covers the moment plugin's bucket-aware image handling: relative image paths
matching a configured bucket prefix resolve to absolute URLs (popup_image /
OG chain) only when the bucket feature is enabled; everything else keeps the
historical behaviour. No MkDocs build required.
"""

import sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
# mkdocs_moment is imported as a top-level package (the MkDocs hook loader
# puts plugins/ on sys.path), so mirror that here
sys.path.insert(0, str(REPO_ROOT / "plugins"))

from mkdocs_moment.models import Moment  # noqa: E402
from mkdocs_moment.plugin import MomentPlugin  # noqa: E402

MAPPINGS = [{"prefix": "assets/bucket/", "base_url": "http://xxx.r2.dev/web-assets/img"}]


def _moment(html: str) -> Moment:
    return Moment(
        id="test-001",
        date=datetime(2026, 8, 10, 10, 0),
        slug="test-001",
        source_path="moments/test-001.md",
        permalink="/moments/2026-08/test-001/",
        content="",
        html=html,
    )


class TestFirstImageBucket:
    def test_bucket_relative_path_rewritten(self):
        plugin = MomentPlugin()
        plugin._bucket = {"enabled": True, "mappings": MAPPINGS}
        moment = _moment('<img src="../../assets/bucket/food.webp">')
        assert plugin._first_image(moment) == "http://xxx.r2.dev/web-assets/img/food.webp"

    def test_bucket_disabled_ignores_relative(self):
        plugin = MomentPlugin()
        plugin._bucket = {"enabled": False, "mappings": []}
        moment = _moment('<img src="../../assets/bucket/food.webp">')
        assert plugin._first_image(moment) is None

    def test_unmatched_relative_ignored(self):
        plugin = MomentPlugin()
        plugin._bucket = {"enabled": True, "mappings": MAPPINGS}
        moment = _moment('<img src="./food.webp">')
        assert plugin._first_image(moment) is None

    def test_absolute_and_remote_untouched(self):
        plugin = MomentPlugin()
        plugin._bucket = {"enabled": True, "mappings": MAPPINGS}
        assert plugin._first_image(_moment('<img src="/moments/t/food.webp">')) == (
            "/moments/t/food.webp"
        )
        assert plugin._first_image(_moment('<img src="https://cdn.example/x.webp">')) == (
            "https://cdn.example/x.webp"
        )


class TestLazyBucketDefault:
    def test_class_default_before_on_config(self):
        assert MomentPlugin()._bucket == {"enabled": False, "mappings": []}


class TestMixedMediaBucketPaths:
    """Raw <video>/<source> paths follow the same local→bucket rewrite as
    markdown images (poster included)."""

    def _render(self, md):
        plugin = MomentPlugin()
        plugin._load_config({"path": "moments"})
        return plugin._render_content(
            md, {"markdown_extensions": [], "mdx_configs": {}}, "moments/2026-12/24-0111.md"
        )

    def test_local_paths_are_site_root(self):
        html = self._render(
            "![a](../../assets/bucket/2026/12/a.webp)\n\n"
            '<div class="moment-video-wrap"><video class="moment-video" controls '
            'poster="../../assets/bucket/2026/12/clip.poster.webp">'
            '<source src="../../assets/bucket/2026/12/clip.mp4" type="video/mp4">'
            "</video></div>"
        )
        # video src/poster normalize to /assets/... (served locally when the
        # bucket rewrite is off); markdown image keeps its /moments/... root form
        assert 'src="/assets/bucket/2026/12/clip.mp4"' in html
        assert 'poster="/assets/bucket/2026/12/clip.poster.webp"' in html
        assert 'src="/moments/2026-12/../../assets/bucket/2026/12/a.webp"' in html

    def test_bucket_urls_rewritten_for_images_and_video(self):
        from shared.bucket import rewrite_html

        html = self._render(
            "![a](../../assets/bucket/2026/12/a.webp)\n\n"
            '<div class="moment-video-wrap"><video class="moment-video" controls '
            'poster="../../assets/bucket/2026/12/clip.poster.webp">'
            '<source src="../../assets/bucket/2026/12/clip.mp4" type="video/mp4">'
            "</video></div>"
        )
        out = rewrite_html(html, MAPPINGS)
        assert 'src="http://xxx.r2.dev/web-assets/img/2026/12/a.webp"' in out
        assert 'href="http://xxx.r2.dev/web-assets/img/2026/12/a.webp"' in out
        assert 'poster="http://xxx.r2.dev/web-assets/img/2026/12/clip.poster.webp"' in out
        assert 'src="http://xxx.r2.dev/web-assets/img/2026/12/clip.mp4"' in out
