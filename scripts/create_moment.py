"""Create a new Moment entry.

Usage:
    uv run python scripts/create_moment.py "Content text"
    uv run python scripts/create_moment.py "Content text" --image photo.jpg
    uv run python scripts/create_moment.py "Content text" --image a.jpg --image b.png
    uv run python scripts/create_moment.py "Content text" --image a.jpg --image b.png \
        --caption "第一张" --caption "第二张"
    uv run python scripts/create_moment.py "Content text" --image photo.jpg --no-upload
    uv run python scripts/create_moment.py "Content text" --tags food,film --meta rating=4
    uv run python scripts/create_moment.py "Content text" --place "徐汇滨江某咖啡店" \
        --lng 121.47 --lat 31.16
    uv run python scripts/create_moment.py "Content text" --slug my-slug --draft
    uv run python scripts/create_moment.py "Content text" --time "9am"
    uv run python scripts/create_moment.py "Content text" --time "yesterday 9am"
    uv run python scripts/create_moment.py "Content text" --time "30 9pm"
    uv run python scripts/create_moment.py "Content text" --image photo.jpg --time-from-exif
    uv run python scripts/create_moment.py "Content text" --video clip.mov --draft
    uv run python scripts/create_moment.py "Content text" --meta name="La Mian" --meta rating=4
    uv run python scripts/create_moment.py "Synced text" --source https://example.com/@me/123 \
        --filename-prefix mastodon- --suffix --draft

Images (``--image``, repeatable): each source is converted to WebP
(PNG/JPG/JPEG at ``extra.optimize_images.quality``, optionally downscaled to
``extra.optimize_images.max_dimension``; .webp sources are copied as-is),
staged under ``docs/assets/bucket/`` (git-ignored preview copy) and
uploaded to the bucket with ``bucket-upload``'s key rule
(``extra.bucket.upload.rule``). The md link is written as a local relative
path under ``assets/bucket/``, which the build rewrites to the bucket URL
(see internal/bucket-design.md). GPS coordinates embedded in the photo EXIF
are read and saved as ``lng``/``lat`` (WGS-84) when no explicit
``--lng/--lat`` are given. With ``--time-from-exif`` the first photo's EXIF
capture time (DateTimeOriginal) becomes the moment ``date:`` instead of
``--time``/now. ``--no-upload`` stages the WebP locally without
the rclone upload (e.g. for a later ``poe bucket-upload`` / PicList).

Videos (``--video``, repeatable): each source is transcoded to a web MP4
(H.264/yuv420p, max ``extra.optimize_video.max_dimension`` wide, CRF from
config, metadata stripped, faststart), a poster WebP is extracted next to
it (``<stem>.poster.webp``), both are staged under ``docs/assets/bucket/``
and uploaded with the same key rule (``.mp4`` suffix). The moment embeds
it as raw ``<video class="moment-video">`` markup — moment pages enhance it
with Plyr (docs/assets/javascripts/moment-video.js). ``--no-upload`` stages
locally only, same as images.
"""

import argparse
import calendar
import json
import math
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import yaml

# bootstrap repo root so `shared/` is importable regardless of how this runs
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.bucket_sync import _generic_mapping, resolve_remote
from scripts.bucket_upload import (
    DEFAULT_FALLBACK_NAME,
    DEFAULT_RULE,
    _bucket_config,
    _clamp_quality,
    _pick,
    _resolve_max_size_mb,
    _unique_relative_path,
    config_quality,
    render_rule,
    resolve_quality,
    sanitize_filename,
)
from scripts.optimize_images import IMAGE_EXTENSIONS, config_max_dimension, convert_to_webp
from scripts.optimize_video import (
    VIDEO_EXTENSIONS,
    extract_poster,
    transcode_video,
    video_config,
)
from shared.bucket import is_enabled as bucket_is_enabled
from shared.date import parse_datetime_arg
from shared.env import load_env_files
from shared.gcj02 import gcj02_to_wgs84

EDITOR = os.environ.get("EDITOR", "vim")

# png/jpg/jpeg are re-encoded to WebP; .webp sources are uploaded as-is
_IMAGE_TYPES = IMAGE_EXTENSIONS | {".webp"}


def _meta_value(v: str) -> str:
    """Format a ``--meta`` value for the YAML frontmatter.

    Plain integer strings stay bare (``rating: 4`` → int in YAML); anything
    else is double-quoted via JSON so special characters (``:``, ``#``,
    quotes, leading/trailing spaces) can never break the frontmatter.
    """
    try:
        int(v)
    except ValueError:
        return json.dumps(v, ensure_ascii=False)
    return v


def _yaml_scalar(v: str) -> str:
    """Format a user string (tag / place) for YAML frontmatter.

    Plain-scalar-safe values (letters, digits, ``_``/``-``/``.``, Chinese)
    stay bare; anything a YAML parser could misread — ``foo: bar`` as a
    mapping, ``#tag`` as a comment, ``1_000``/``0x1F`` as ints, booleans,
    dates, quotes — is double-quoted via JSON (always valid YAML). The
    round-trip check uses the SAME yaml loader as the moment plugin, so
    quoting decisions can never disagree with how the frontmatter parses.

    NOTE: contract differs from ``_meta_value`` (which deliberately keeps
    bare ints so ``rating: 4`` stays an int) — tags/place must ALWAYS parse
    back as strings, so numbers/bools are quoted here. Do not merge them.
    """
    if not re.fullmatch(r"[A-Za-z0-9_\-.\u4e00-\u9fff]+", v or ""):
        return json.dumps(v, ensure_ascii=False)
    try:
        if yaml.safe_load(v) == v:
            return v
    except yaml.YAMLError:
        pass
    return json.dumps(v, ensure_ascii=False)


def _parse_tags(raw: list[str]) -> list[str]:
    """Flatten repeated/comma-separated ``--tags`` into a deduped list.

    ``general`` is always first (the site's default tag); user tags follow in
    first-seen order (duplicates across flags collapse).
    """
    tags: list[str] = []
    for item in raw or []:
        for part in item.split(","):
            part = part.strip()
            if part and part not in tags:
                tags.append(part)
    if "general" not in tags:
        tags.insert(0, "general")
    return tags


def _dms_to_degrees(value, negative: bool) -> float | None:
    """Convert an EXIF GPS DMS value to decimal degrees (or None).

    Values read back as (IFDRational|float, ...) DMS tuples or a bare decimal
    float (modern files); non-finite/unparseable input → None.
    """
    try:
        if isinstance(value, (tuple, list)):
            deg, mn, sec = (float(v) for v in value[:3])
        else:
            deg, mn, sec = float(value), 0.0, 0.0
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (deg, mn, sec)):
        return None
    result = deg + mn / 60.0 + sec / 3600.0
    return -result if negative else result


def exif_gps(path: Path) -> tuple[float, float] | None:
    """Read WGS-84 ``(lng, lat)`` from the image's EXIF GPS IFD, else None.

    Photos without GPS data return None silently (the common case); unreadable
    EXIF prints a warning. Out-of-range coordinates are dropped.
    """
    try:
        from PIL import Image

        with Image.open(path) as im:
            gps = im.getexif().get_ifd(0x8825)  # GPSInfo IFD
    except Exception as exc:
        print(f"  [WARN]  {path.name}: cannot read EXIF: {exc}", file=sys.stderr)
        return None
    if not gps or 2 not in gps or 4 not in gps:
        return None
    lat = _dms_to_degrees(gps.get(2), str(gps.get(1, "")).upper() == "S")
    lng = _dms_to_degrees(gps.get(4), str(gps.get(3, "")).upper() == "W")
    if lat is None or lng is None or not (-90 <= lat <= 90) or not (-180 <= lng <= 180):
        return None
    return lng, lat


def exif_camera_date(path: Path) -> tuple[str, str]:
    """Read ``(camera, photo_date)`` from the image EXIF, else ``("", "")``.

    ``camera`` = Make + Model joined (e.g. ``SONY ILCE-7M4``); ``photo_date``
    = the capture time normalized to ``YYYY-MM-DD HH:MM``. Missing/empty
    values come back as ``""``; unreadable EXIF prints a warning (like
    ``exif_gps``). EXIF survives the WebP conversion (see
    internal/moment-design.md), but this reads the SOURCE before conversion.

    Date lookup order (first hit wins): the Exif **sub-IFD** (0x8769) tags
    0x9003 (DateTimeOriginal) then 0x9004 (DateTimeDigitized), then the same
    tags at the top level (some writers — including Pillow's own
    ``exif[0x9003] = …`` — put them there). Standards-compliant
    cameras/Lightroom keep 0x9003 in the sub-IFD, where a top-level-only read
    would miss it. IFD0 0x0132 (DateTime) is deliberately NOT consulted: it
    is the file's modified/export time, not the capture time.
    """
    camera = photo_date = ""
    try:
        from PIL import Image

        with Image.open(path) as im:
            exif = im.getexif()
        make = str(exif.get(0x010F) or "").strip()  # Make
        model = str(exif.get(0x0110) or "").strip()  # Model
        parts = [p for p in (make, model) if p]
        if parts:
            camera = " ".join(parts)
        sub = exif.get_ifd(0x8769)  # Exif sub-IFD (real cameras store dates here)
        raw_date = ""
        for tag in (0x9003, 0x9004):  # DateTimeOriginal, DateTimeDigitized
            raw_date = str(sub.get(tag) or exif.get(tag) or "").strip()
            if raw_date:
                break
        m = re.match(r"^(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2})(?::\d{2})?$", raw_date)
        if m:
            year, mon, day, hour, minute = (int(m.group(i)) for i in range(1, 6))
            # range-check so a corrupt EXIF can never write an impossible date
            # (e.g. "2026:99:99 99:99", or Feb 30) into the frontmatter
            if (
                1 <= mon <= 12
                and 1 <= day <= calendar.monthrange(year, mon)[1]
                and 0 <= hour <= 23
                and 0 <= minute <= 59
            ):
                photo_date = f"{year:04d}-{mon:02d}-{day:02d} {hour:02d}:{minute:02d}"
    except Exception as exc:
        print(f"  [WARN]  {path.name}: cannot read EXIF: {exc}", file=sys.stderr)
    return camera, photo_date


def _dt_from_exif(images: list[str]) -> tuple[datetime, dict[str, tuple[str, str]]]:
    """Moment date from the first image with a usable EXIF capture time.

    Inline ``path|caption`` forms are stripped; photos without a date are
    skipped (first usable wins, mirroring the EXIF-GPS rule). The date itself
    is resolved by ``exif_camera_date`` (DateTimeOriginal → DateTimeDigitized,
    sub-IFD first). When no photo carries a date the moment still
    gets created with the current time plus a warning — the ``date:`` field
    always stays valid.

    Returns ``(dt, cache)``: ``cache`` maps each inspected path to its
    ``(camera, photo_date)`` EXIF read, so the caller's per-image pass reuses
    that result instead of re-reading the same file (the selected photo is
    the one most likely to be read twice).
    """
    cache: dict[str, tuple[str, str]] = {}
    for raw in images:
        key = raw.partition("|")[0].strip()
        cam, pdate = exif_camera_date(Path(key).expanduser())
        cache[key] = (cam, pdate)
        if pdate:
            dt = parse_datetime_arg(pdate)
            print(f"  Time:    {dt.strftime('%Y-%m-%d %H:%M')} (from EXIF)")
            return dt, cache
    print(
        "  [WARN]  no EXIF capture time (DateTimeOriginal/DateTimeDigitized) on the "
        "photos — falling back to now",
        file=sys.stderr,
    )
    return parse_datetime_arg(None), cache


def _stage_webp(src: Path, webp: Path, quality: int, max_dimension: int | None) -> bool:
    """Produce the WebP at *webp* from *src* (True on success).

    PNG/JPG/JPEG are re-encoded at *quality* via ``convert_to_webp`` (EXIF
    preserved, mirrors ``bucket-upload``); ``max_dimension`` optionally caps
    the longest edge (opt-in, off by default); .webp sources are copied as-is
    (no re-encode, so the cap does not apply). The target is removed first so
    a stale file from a failed run never masks a fresh conversion.
    """
    webp.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".webp":
        if not webp.exists():
            shutil.copy2(src, webp)
        return True
    webp.unlink(missing_ok=True)
    dst = convert_to_webp(src, quality=quality, dst=webp, max_dimension=max_dimension)
    return dst is not None or webp.is_file()


def _process_image(
    raw: str,
    *,
    now,
    local_dir: Path,
    quality: int,
    max_dimension: int | None,
    max_bytes: int,
    fallback: str,
    rule: str,
    remote: str,
    bucket: str,
    remote_prefix: str,
    upload: bool,
) -> Path | None:
    """Convert one image, upload it to the bucket and return the staged WebP.

    Key rendering mirrors ``bucket-upload`` (``extra.bucket.upload.rule`` on
    *now*, sanitized stem, ``-2`` suffix on same-second collisions). Returns
    None on any failure — upload errors degrade to a local-only stage with a
    warning (the md link still works in dev/VSCode preview).
    """
    src = Path(raw).expanduser()
    if not src.is_file():
        print(f"  [WARN]  path not found: {raw}", file=sys.stderr)
        return None
    if src.suffix.lower() not in _IMAGE_TYPES:
        print(f"  [WARN]  unsupported image type: {src.suffix} ({raw})", file=sys.stderr)
        return None
    if src.stat().st_size > max_bytes:
        print(
            f"  [WARN]  {raw}: {src.stat().st_size / 1e6:.1f}MB exceeds the "
            f"{max_bytes / 1e6:g}MB image limit — skipped",
            file=sys.stderr,
        )
        return None

    stem = sanitize_filename(src.stem, fallback)
    rendered = render_rule(rule, now, stem)
    if not rendered.lower().endswith(".webp"):
        rendered += ".webp"
    rel = _unique_relative_path(rendered, local_dir)
    webp = local_dir / rel

    if not _stage_webp(src, webp, quality, max_dimension):
        print(f"  [SKIP]  {src}: conversion failed", file=sys.stderr)
        return None

    print(f"  [IMAGE]  {src} -> {webp}")
    if upload:
        key = f"{remote_prefix}/{rel}" if remote_prefix else rel
        rpath = f"{remote}:{bucket}/{key}"
        rc = subprocess.call(
            ["rclone", "copyto", str(webp), rpath, "--s3-no-check-bucket", "--progress"]
        )
        if rc != 0:
            print(
                f"  [WARN]  upload failed (rclone rc={rc}) — staged locally at {webp}; "
                f"upload it later via PicList or rclone (key: {key})",
                file=sys.stderr,
            )
        else:
            print(f"  [UPLOAD]  {rpath}")
    return webp


def _bucket_context(args) -> dict:
    """Bucket config + local staging/upload settings shared by --image/--video.

    R2 credentials / BUCKET_* overrides come from .env (like bucket-upload).
    Targets THE generic (shortest-prefix) mapping, never mappings[0] —
    specific prefixes like assets/bucket/running/ are listed FIRST in
    mkdocs.yml so URL rewriting matches them before the generic
    assets/bucket/; moment media must still target the generic mapping
    (assets/bucket/ → data/img), see bucket_sync._generic_mapping. An empty
    mapping keeps the "no mappings → upload disabled" fallback (no
    SystemExit).
    """
    load_env_files()
    cfg = _bucket_config()
    mapping = _generic_mapping(cfg) if cfg.get("mappings") else {}
    if mapping and not str(mapping.get("prefix") or "").strip():
        # a mapping without a usable prefix would stage at the bucket root
        # and upload with an empty object prefix — treat it as absent so the
        # "no mappings → upload disabled" fallback applies (local stage only),
        # never a root-level upload
        mapping = {}
    upload_cfg = cfg.get("upload") or {}
    quality = _clamp_quality(resolve_quality(None, config_quality()))
    max_dimension = config_max_dimension()
    max_bytes = int(
        _resolve_max_size_mb(None, str(upload_cfg.get("max_size_mb") or "")) * 1024 * 1024
    )
    fallback = _pick(
        None,
        "BUCKET_UPLOAD_FALLBACK_NAME",
        str(upload_cfg.get("fallback_name") or DEFAULT_FALLBACK_NAME),
    )
    rule = _pick(None, "BUCKET_UPLOAD_RULE", str(upload_cfg.get("rule") or DEFAULT_RULE))
    prefix = _pick(None, "BUCKET_SYNC_PREFIX", str(mapping.get("prefix") or "assets/bucket/"))
    # cwd-based (not REPO_ROOT): the bot runs inside a worktree whose
    # docs/assets/bucket is symlinked to the main repo, and the md link must
    # stay relative to the moment file inside that worktree — a REPO_ROOT-
    # anchored local_dir would cross the worktree boundary and produce a
    # broken link.
    local_dir = Path.cwd() / "docs" / prefix.strip("/")

    upload = not args.no_upload
    if upload and shutil.which("rclone") is None:
        print(
            "create-moment: WARNING rclone not found — media staged locally without "
            "upload (install rclone or re-upload later with poe bucket-upload)",
            file=sys.stderr,
        )
        upload = False
    if upload and not mapping:
        print(
            "create-moment: WARNING extra.bucket has no mappings — media staged "
            "locally without upload",
            file=sys.stderr,
        )
        upload = False

    remote = bucket = remote_prefix = ""
    if upload:
        remote = resolve_remote(None, label="create-moment")
        bucket = _pick(None, "BUCKET_SYNC_BUCKET", str(mapping.get("bucket") or ""))
        if not bucket:
            bucket = remote
            print(
                "create-moment: WARNING bucket name fell back to the rclone remote name — "
                "set BUCKET_SYNC_BUCKET (.env) or mappings[].bucket (mkdocs.yml)",
                file=sys.stderr,
            )
        remote_prefix = _pick(
            None, "BUCKET_SYNC_REMOTE_PREFIX", str(mapping.get("remote_prefix") or "")
        )
    return {
        "cfg": cfg,
        "quality": quality,
        "max_dimension": max_dimension,
        "max_bytes": max_bytes,
        "fallback": fallback,
        "rule": rule,
        "local_dir": local_dir,
        "upload": upload,
        "remote": remote,
        "bucket": bucket,
        "remote_prefix": remote_prefix,
    }


def _process_video(
    raw: str,
    *,
    now,
    local_dir: Path,
    vcfg: dict,
    poster_quality: int,
    poster_max_dimension: int | None,
    fallback: str,
    rule: str,
    remote: str,
    bucket: str,
    remote_prefix: str,
    upload: bool,
) -> tuple[Path, Path | None] | None:
    """Transcode one video, extract a poster, upload both, return (mp4, poster).

    Key rendering mirrors ``_process_image`` (same rule; ``.mp4`` suffix
    instead of ``.webp``; the poster is ``<stem>.poster.webp`` beside the
    video). The size limit applies to the transcoded output, not the phone
    source. Returns None on failure — upload errors degrade to a local-only
    stage with a warning (same as images).
    """
    src = Path(raw).expanduser()
    if not src.is_file():
        print(f"  [WARN]  path not found: {raw}", file=sys.stderr)
        return None
    if src.suffix.lower() not in VIDEO_EXTENSIONS:
        print(f"  [WARN]  unsupported video type: {src.suffix} ({raw})", file=sys.stderr)
        return None

    stem = sanitize_filename(src.stem, fallback)
    rendered = render_rule(rule, now, stem)
    if rendered.lower().endswith(".mp4"):
        rendered = rendered[: -len(".mp4")]
    rel = _unique_relative_path(rendered + ".mp4", local_dir)
    video_path = local_dir / rel
    poster_rel = str(Path(rel).with_suffix("")) + ".poster.webp"
    poster_path = local_dir / poster_rel

    out = transcode_video(
        src,
        video_path,
        max_dimension=vcfg["max_dimension"],
        crf=vcfg["crf"],
        fps=vcfg["fps"],
        audio_bitrate=vcfg["audio_bitrate"],
        preset=vcfg["preset"],
    )
    if out is None:
        print(f"  [SKIP]  {src}: video transcode failed", file=sys.stderr)
        return None
    size = video_path.stat().st_size
    max_bytes = int(vcfg["max_size_mb"] * 1024 * 1024)
    if size > max_bytes:
        print(
            f"  [WARN]  {raw}: transcoded {size / 1e6:.1f}MB exceeds the "
            f"{vcfg['max_size_mb']:g}MB video limit — skipped",
            file=sys.stderr,
        )
        video_path.unlink(missing_ok=True)
        return None

    poster = extract_poster(
        video_path,
        poster_path,
        quality=poster_quality,
        max_dimension=poster_max_dimension,
    )
    if poster is None:
        print(f"  [WARN]  {src}: no poster extracted — video without poster", file=sys.stderr)
    print(f"  [VIDEO]  {src} -> {video_path}  ({size / 1e6:.1f}MB)")

    if upload:
        uploads = [(video_path, rel)]
        if poster is not None:
            uploads.append((poster_path, poster_rel))
        for local_file, key_rel in uploads:
            key = f"{remote_prefix}/{key_rel}" if remote_prefix else key_rel
            rpath = f"{remote}:{bucket}/{key}"
            rc = subprocess.call(
                ["rclone", "copyto", str(local_file), rpath, "--s3-no-check-bucket", "--progress"]
            )
            if rc != 0:
                print(
                    f"  [WARN]  upload failed (rclone rc={rc}) — staged locally at "
                    f"{local_file}; upload it later via PicList or rclone (key: {key})",
                    file=sys.stderr,
                )
            else:
                print(f"  [UPLOAD]  {rpath}")
    return video_path, poster


def _video_snippet(video_link: str, poster_link: str | None) -> str:
    """Moment markdown snippet for one video (Plyr-enhanced in moment pages)."""
    poster = f' poster="{poster_link}"' if poster_link else ""
    return (
        '<div class="moment-video-wrap">'
        f'<video class="moment-video" controls playsinline preload="metadata"{poster}>'
        f'<source src="{video_link}" type="video/mp4">'
        "</video></div>"
    )


def main():
    parser = argparse.ArgumentParser(description="Create a new Moment")
    parser.add_argument("content", nargs="?", help="Moment content (opens editor if empty)")
    parser.add_argument(
        "--no-editor",
        action="store_true",
        help=(
            "with empty content: skip the editor step — for non-interactive / "
            "bot use (e.g. photo-only moments; the bot subprocess has no TTY)"
        ),
    )
    parser.add_argument(
        "--image",
        action="append",
        metavar="PATH",
        help=(
            "photo(s): converted to WebP, uploaded to the bucket and linked via "
            "assets/bucket/ (repeatable); EXIF GPS fills --lng/--lat when absent. "
            'A caption (alt text) can be attached inline: --image "path|caption"'
        ),
    )
    parser.add_argument(
        "--video",
        action="append",
        metavar="PATH",
        help=(
            "video(s): transcoded to web MP4 (H.264, extra.optimize_video), poster "
            "WebP extracted, uploaded to the bucket and embedded as <video> (repeatable)"
        ),
    )
    parser.add_argument(
        "--no-upload",
        action="store_true",
        help=(
            "with --image/--video: stage the file under docs/assets/bucket/ only — "
            "skip the rclone upload"
        ),
    )
    parser.add_argument(
        "--caption",
        action="append",
        metavar="TEXT",
        help=(
            "per-image caption (order-matched to --image); images without an "
            "inline path|caption are filled in order. Prefer the inline form "
            "for exact pairing; the caption becomes the markdown image's "
            "alt text (the [ ] in ![alt](src))"
        ),
    )
    parser.add_argument(
        "--tags",
        action="append",
        metavar="TAG",
        help="tag(s) — comma-separated and/or repeatable (default: general)",
    )
    parser.add_argument("--slug", help="Custom slug for the filename")
    parser.add_argument(
        "--draft",
        action="store_true",
        help="Mark as draft (hidden in production builds, kept in dev)",
    )
    parser.add_argument(
        "--time",
        help=(
            "Publish date/time (default: now). Examples: 9am, 21:30, "
            "yesterday 9am, 30 9pm, 2026-07-30 21:36"
        ),
    )
    parser.add_argument(
        "--time-from-exif",
        action="store_true",
        help=(
            "use the first --image photo's EXIF capture time as the moment date "
            "(DateTimeOriginal, else DateTimeDigitized; default: --time or now); "
            "mutually exclusive with --time"
        ),
    )
    parser.add_argument(
        "--dir", default="docs/moments", help="Moment data directory (default: docs/moments)"
    )
    parser.add_argument("--place", help="Location display text (e.g. 徐汇滨江某咖啡店)")
    parser.add_argument("--lng", type=float, help="Longitude (coordinate system per --crs)")
    parser.add_argument("--lat", type=float, help="Latitude (coordinate system per --crs)")
    parser.add_argument(
        "--crs",
        choices=["wgs84", "gcj02"],
        default="wgs84",
        help=(
            "Coordinate system of --lng/--lat: wgs84 (default) or gcj02 "
            "(Amap/Baidu; converted to WGS-84 before saving)"
        ),
    )
    parser.add_argument("--region", help="Map region (e.g. shanghai); auto-probed when omitted")
    parser.add_argument(
        "--source",
        help=(
            "original post URL stored as a top-level `source:` frontmatter field "
            "(e.g. a synced Mastodon status); omitted → no `source:` field"
        ),
    )
    parser.add_argument(
        "--filename-prefix",
        help=(
            "prefix prepended to the moment filename, e.g. `mastodon-` → "
            "mastodon-DD-HHMM.md (letters/digits/_/- only)"
        ),
    )
    parser.add_argument(
        "--suffix",
        action="store_true",
        help=(
            "when the target file already exists, append -2/-3/... instead of "
            "failing (default: error out, never overwrite)"
        ),
    )
    parser.add_argument(
        "--meta",
        action="append",
        metavar="KEY=VALUE",
        help=(
            'Metadata key/value (repeatable), e.g. --meta name="La Mian" --meta rating=4; '
            "rendered per extra.moment.meta_fields in mkdocs.yml"
        ),
    )
    args = parser.parse_args()

    if (args.lng is None) != (args.lat is None):
        parser.error("--lng and --lat must be given together")
    if args.slug and not re.fullmatch(r"[A-Za-z0-9_-]+", args.slug):
        # the slug is embedded in the filename (``DD-HHMM-{slug}.md``) — a
        # ``/`` or ``..`` would escape the month dir (path traversal) or
        # crash on a missing parent dir; restrict the charset
        parser.error(f"--slug must be letters/digits/_/- only, got {args.slug!r}")
    if args.filename_prefix and not re.fullmatch(r"[A-Za-z0-9_-]+", args.filename_prefix):
        parser.error(
            f"--filename-prefix must be letters/digits/_/- only, got {args.filename_prefix!r}"
        )

    exif_cache: dict[str, tuple[str, str]] = {}
    if args.time_from_exif:
        if args.time is not None:
            parser.error("--time and --time-from-exif are mutually exclusive")
        if not args.image:
            parser.error("--time-from-exif requires --image (the date is read from the photo)")
        dt, exif_cache = _dt_from_exif(args.image)
    else:
        dt = parse_datetime_arg(args.time)
    month_dir = dt.strftime("%Y-%m")
    time_slug = dt.strftime("%d-%H%M")
    prefix = args.filename_prefix or ""
    filename = f"{prefix}{time_slug}{'-' + args.slug if args.slug else ''}.md"

    full_dir = os.path.join(args.dir, month_dir)
    os.makedirs(full_dir, exist_ok=True)

    filepath = os.path.join(full_dir, filename)
    if os.path.exists(filepath):
        if not args.suffix:
            print(
                f"create-moment: ERROR target already exists: {filepath} "
                "(pass --suffix to pick the next free name)",
                file=sys.stderr,
            )
            return 1
        base = filename[: -len(".md")]
        n = 2
        while os.path.exists(os.path.join(full_dir, f"{base}-{n}.md")):
            n += 1
        filepath = os.path.join(full_dir, f"{base}-{n}.md")

    # --- images: WebP + bucket + GPS from EXIF -----------------------------
    image_links: list[str] = []
    video_snippets: list[str] = []
    inline_captions: list[str] = []
    gps: tuple[float, float] | None = None
    camera = photo_date = ""  # EXIF Make/Model + DateTimeOriginal → meta
    ctx = _bucket_context(args) if (args.image or args.video) else None
    if args.image and ctx:
        # each --image may carry an inline caption: ``path|caption`` (the
        # exact pairing the console's paired rows emit; sparse captions stay
        # attached to the right image)
        for raw in args.image:
            path, sep, inline = raw.partition("|")
            webp = _process_image(
                path.strip(),
                now=dt,
                local_dir=ctx["local_dir"],
                quality=ctx["quality"],
                max_dimension=ctx["max_dimension"],
                max_bytes=ctx["max_bytes"],
                fallback=ctx["fallback"],
                rule=ctx["rule"],
                remote=ctx["remote"],
                bucket=ctx["bucket"],
                remote_prefix=ctx["remote_prefix"],
                upload=ctx["upload"],
            )
            if webp is None:
                continue
            link = Path(os.path.relpath(webp, full_dir)).as_posix()
            image_links.append(link)
            inline_captions.append(inline.strip() if sep else "")
            if gps is None and args.lng is None:
                gps = exif_gps(Path(path.strip()).expanduser())
            if not camera or not photo_date:
                # EXIF Make/Model + DateTimeOriginal → meta (never the date:)
                # — reuse the read _dt_from_exif already did for this path,
                # so the selected photo is only parsed once
                key = path.strip()
                if key in exif_cache:
                    cam, pdate = exif_cache[key]
                else:
                    cam, pdate = exif_camera_date(Path(key).expanduser())
                if cam and not camera:
                    camera = cam
                if pdate and not photo_date:
                    photo_date = pdate

    # --- videos: H.264 MP4 + poster WebP + bucket ---------------------------
    if args.video and ctx:
        vcfg = video_config()
        for raw in args.video:
            res = _process_video(
                raw,
                now=dt,
                local_dir=ctx["local_dir"],
                vcfg=vcfg,
                poster_quality=ctx["quality"],
                poster_max_dimension=vcfg["max_dimension"],
                fallback=ctx["fallback"],
                rule=ctx["rule"],
                remote=ctx["remote"],
                bucket=ctx["bucket"],
                remote_prefix=ctx["remote_prefix"],
                upload=ctx["upload"],
            )
            if res is None:
                continue
            video_path, poster_path = res
            video_link = Path(os.path.relpath(video_path, full_dir)).as_posix()
            poster_link = (
                Path(os.path.relpath(poster_path, full_dir)).as_posix()
                if poster_path is not None
                else None
            )
            video_snippets.append(_video_snippet(video_link, poster_link))

    if ctx and (image_links or video_snippets) and not bucket_is_enabled(ctx["cfg"]):
        print(
            "create-moment: NOTE extra.bucket.enabled is false — assets/bucket/ links "
            "resolve only in dev/VSCode preview until you enable it in mkdocs.yml",
            file=sys.stderr,
        )

    # --- geo: explicit --lng/--lat (per --crs) else GPS from the photo ----
    lng = lat = None
    if args.lng is not None:
        lng, lat = args.lng, args.lat
        if args.crs == "gcj02":
            lng, lat = gcj02_to_wgs84(lng, lat)
            print(f"GCJ-02 -> WGS-84: {args.lng},{args.lat} -> {lng:.6f},{lat:.6f}")
    elif gps is not None:
        lng, lat = gps
        print(f"GPS from EXIF (WGS-84): {lng:.6f},{lat:.6f}")

    tags = _parse_tags(args.tags)

    # captions: inline ``path|caption`` wins; the --caption flags fill the
    # images without an inline caption, in order
    fallback_captions = [c.strip() for c in (args.caption or []) if c.strip()]
    if fallback_captions and not image_links:
        print("Warning: --caption given without any image — ignored", file=sys.stderr)
        fallback_captions = []
    captions: list[str] = []
    for cap in inline_captions:
        if cap:
            captions.append(cap)
        elif fallback_captions:
            captions.append(fallback_captions.pop(0))
        else:
            captions.append("")
    if fallback_captions:
        print(
            f"Warning: {len(fallback_captions)} extra --caption(s) with no matching "
            "image — ignored",
            file=sys.stderr,
        )

    lines = [
        "---",
        f"date: {dt.strftime('%Y-%m-%d %H:%M')}",
    ]
    if args.source:
        lines.append(f"source: {_yaml_scalar(args.source.strip())}")
    lines.append("tags:")
    for t in tags:
        lines.append(f"  - {_yaml_scalar(t)}")
    if args.draft:
        lines.append("draft: true")
    if args.place:
        lines.append(f"place: {_yaml_scalar(args.place)}")
    if lng is not None:
        lines.append(f"lng: {lng:.6f}")
        lines.append(f"lat: {lat:.6f}")
    if args.region:
        lines.append(f"region: {args.region}")
    meta: dict[str, str] = {}
    if args.meta:
        for item in args.meta:
            if "=" not in item:
                parser.error(f"--meta expects KEY=VALUE, got {item!r}")
            k, v = item.split("=", 1)
            key = k.strip()
            # CLI duplicates: last value wins (override semantics) — note this
            # is the opposite of extra.moment.meta_fields config dedupe, which
            # keeps the FIRST definition (typo protection)
            if key in meta:
                print(
                    f"Warning: duplicate --meta key {key!r} — keeping the last value",
                    file=sys.stderr,
                )
            meta[key] = _meta_value(v)
    # EXIF camera/photo date fill meta only when the CLI did not set them
    # (explicit --meta wins). The moment ``date:`` is never overridden.
    # _yaml_scalar (not _meta_value): these must ALWAYS round-trip as strings
    # — _meta_value deliberately keeps bare ints for ratings.
    if camera and "camera" not in meta:
        meta["camera"] = _yaml_scalar(camera)
        print(f"  Camera:  {camera} (from EXIF)")
    if photo_date and "photo_date" not in meta:
        meta["photo_date"] = _yaml_scalar(photo_date)
        print(f"  Photo:   {photo_date} (from EXIF)")
    if meta:
        lines.append("meta:")
        for k, v in meta.items():
            # the KEY rides bare into ``  {key}: {value}`` — quote it when it
            # could be misread as nested YAML (``foo: bar`` would nest)
            safe_key = (
                k if re.fullmatch(r"[A-Za-z0-9_\-. ]+", k) else json.dumps(k, ensure_ascii=False)
            )
            lines.append(f"  {safe_key}: {v}")
    lines += ["---", ""]
    if args.content:
        lines.append(args.content)
    for i, link in enumerate(image_links):
        lines.append("")
        caption = captions[i] if i < len(captions) else ""
        if caption:
            # the caption becomes the markdown image's ALT text (the [ ] in
            # ![alt](src)) — never a separate line; brackets are stripped so
            # they can't break the link syntax, and newlines are flattened
            # (a line break inside the [ ] would split the image link in two)
            alt = (
                caption.replace("[", "")
                .replace("]", "")
                .replace("(", "")
                .replace(")", "")
                .replace("\r", " ")
                .replace("\n", " ")
            )
            lines.append(f"![{alt}]({link})")
        else:
            lines.append(f"![Image]({link})")
    for snippet in video_snippets:
        lines.append("")
        lines.append(snippet)
    lines.append("")

    with open(filepath, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    if not args.content and not args.no_editor:
        ret = subprocess.call([EDITOR, filepath])
        if ret != 0:
            print(f"Warning: editor exited with code {ret}")

    print(f"Created: {filepath}")
    if image_links:
        print(f"Images:  {', '.join(image_links)}")
    if video_snippets:
        print(f"Videos:  {len(video_snippets)} embedded (Plyr-enhanced in moment pages)")
    if image_links or video_snippets:
        print("         (assets/bucket/ links are rewritten to the bucket URL at build time)")
    if args.image and not image_links:
        # the moment is saved (content-only) but the run must not look like a
        # success — a bot would open a PR with a broken (imageless) moment
        print(
            "create-moment: ERROR all images failed — moment saved without images; "
            "exit code 1 so the bot does not publish it",
            file=sys.stderr,
        )
        return 1
    if args.video and not video_snippets:
        print(
            "create-moment: ERROR all videos failed — moment saved without videos; "
            "exit code 1 so the bot does not publish it",
            file=sys.stderr,
        )
        return 1
    print("Preview: uv run poe server  →  http://localhost:8000/moments/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
