"""Transcode a video to a web-friendly H.264 MP4 (optionally a poster WebP).

Phone videos are usually HEVC/HDR/4K and 30-100MB for half a minute — too
large for the bucket upload limit and unplayable in many browsers. This tool
re-encodes them to H.264 (yuv420p, max 1280px long edge, faststart) and strips
container metadata (GPS, device tags), typically landing at 3-8MB for 30s.
An optional poster frame (WebP) gives the player a preview image.

Defaults live in ``extra.optimize_video`` in mkdocs.yml (max_dimension, crf,
fps, audio_bitrate, preset, max_size_mb). It is also imported as a library by
``bucket-upload`` and ``create-moment --video``.

Usage:
    uv run poe optimize-video clip.mov
    uv run poe optimize-video clip.mov -o clip.mp4 --poster
    uv run poe optimize-video clip.mov --max-dimension 720 --crf 29 --no-audio
"""

from __future__ import annotations

import argparse
import math
import shutil
import subprocess
import sys
from pathlib import Path

# bootstrap repo root so `shared/` / `scripts/` are importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.optimize_images import DEFAULT_WEBP_QUALITY, config_quality, convert_to_webp
from shared.mkdocs_yaml import load_extra

# input containers accepted by the transcoder (output is always .mp4)
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}

DEFAULT_MAX_DIMENSION = 1280
DEFAULT_CRF = 27
DEFAULT_FPS = 30
DEFAULT_AUDIO_BITRATE = "128k"
DEFAULT_PRESET = "medium"
DEFAULT_MAX_SIZE_MB = 20.0


def _cfg_int(cfg: dict, key: str, default: int, *, allow_zero: bool = False) -> int:
    """Read an int from extra.optimize_video (invalid values warn + default)."""
    raw = cfg.get(key)
    if raw is None:
        return default
    try:
        if isinstance(raw, bool):
            raise ValueError(raw)
        value = int(raw)
        if value < 0 or (value == 0 and not allow_zero):
            raise ValueError(raw)
        return value
    except (TypeError, ValueError):
        print(
            f"  [WARN] invalid {key} in mkdocs.yml extra.optimize_video: {raw!r} — using {default}",
            file=sys.stderr,
        )
        return default


def _cfg_float(cfg: dict, key: str, default: float) -> float:
    raw = cfg.get(key)
    if raw is None:
        return default
    try:
        if isinstance(raw, bool):
            raise ValueError(raw)
        value = float(raw)
        if not math.isfinite(value) or value <= 0:
            raise ValueError(raw)
        return value
    except (TypeError, ValueError):
        print(
            f"  [WARN] invalid {key} in mkdocs.yml extra.optimize_video: {raw!r} — using {default}",
            file=sys.stderr,
        )
        return default


def video_config() -> dict:
    """Resolved defaults from ``extra.optimize_video`` in mkdocs.yml.

    ``max_dimension`` / ``fps`` of 0 disable that filter (no scaling / keep
    source frame rate); all other values are positive. Missing keys fall back
    to the module defaults above.
    """
    cfg = load_extra("optimize_video", label="optimize-video")
    max_dimension = _cfg_int(cfg, "max_dimension", DEFAULT_MAX_DIMENSION, allow_zero=True)
    fps = _cfg_int(cfg, "fps", DEFAULT_FPS, allow_zero=True)
    crf = _cfg_int(cfg, "crf", DEFAULT_CRF)
    bitrate = str(cfg.get("audio_bitrate") or DEFAULT_AUDIO_BITRATE).strip()
    preset = str(cfg.get("preset") or DEFAULT_PRESET).strip()
    return {
        "max_dimension": max_dimension or None,
        "crf": crf,
        "fps": fps or None,
        "audio_bitrate": bitrate or DEFAULT_AUDIO_BITRATE,
        "preset": preset or DEFAULT_PRESET,
        "max_size_mb": _cfg_float(cfg, "max_size_mb", DEFAULT_MAX_SIZE_MB),
    }


def _scale_filter(max_dimension: int) -> str:
    """Long-edge cap without upscaling; output stays even (yuv420p/H.264)."""
    return (
        f"scale=w='min(iw,{max_dimension})':h='min(ih,{max_dimension})':"
        "force_original_aspect_ratio=decrease:force_divisible_by=2"
    )


def _ffmpeg_cmd(
    src: Path,
    dst: Path,
    *,
    max_dimension: int | None,
    crf: int,
    fps: int | None,
    audio_bitrate: str,
    strip_audio: bool,
    preset: str,
) -> list[str]:
    """Build the ffmpeg argv for one transcode (exposed for tests)."""
    vf: list[str] = []
    if max_dimension:
        vf.append(_scale_filter(max_dimension))
    if fps:
        vf.append(f"fps={fps}")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src)]
    if vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p"]
    if strip_audio:
        cmd += ["-an"]
    else:
        cmd += ["-c:a", "aac", "-b:a", audio_bitrate]
    # metadata (GPS/device tags) would leak through otherwise; +faststart puts
    # the moov atom up front so browsers can start playing before download ends
    cmd += ["-map_metadata", "-1", "-movflags", "+faststart", str(dst)]
    return cmd


def transcode_video(
    src: Path,
    dst: Path,
    *,
    max_dimension: int | None = None,
    crf: int = DEFAULT_CRF,
    fps: int | None = DEFAULT_FPS,
    audio_bitrate: str = DEFAULT_AUDIO_BITRATE,
    strip_audio: bool = False,
    preset: str = DEFAULT_PRESET,
) -> Path | None:
    """Transcode *src* to a web MP4 at *dst* (returns dst, or None on failure).

    Writes to a sibling temp file and replaces *dst* only after ffmpeg
    succeeds, so a failed run never leaves a truncated video behind.
    """
    src, dst = Path(src), Path(dst)
    if shutil.which("ffmpeg") is None:
        print(
            "  [WARN]  ffmpeg not found — install it first (brew install ffmpeg)", file=sys.stderr
        )
        return None
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f"{dst.stem}.tmp{dst.suffix or '.mp4'}")
    tmp.unlink(missing_ok=True)
    cmd = _ffmpeg_cmd(
        src,
        tmp,
        max_dimension=max_dimension,
        crf=crf,
        fps=fps,
        audio_bitrate=audio_bitrate,
        strip_audio=strip_audio,
        preset=preset,
    )
    rc = subprocess.call(cmd)
    if rc != 0 or not tmp.is_file():
        tmp.unlink(missing_ok=True)
        print(f"  [WARN]  video transcode failed (ffmpeg rc={rc}): {src}", file=sys.stderr)
        return None
    tmp.replace(dst)
    return dst


def extract_poster(
    src: Path,
    dst_webp: Path,
    *,
    at: float = 1.0,
    quality: int = DEFAULT_WEBP_QUALITY,
    max_dimension: int | None = None,
) -> Path | None:
    """Grab a frame at *at* seconds from *src* and save it as WebP at *dst_webp*.

    Falls back to the first frame when the seek fails (very short videos).
    Returns *dst_webp*, or None on failure.
    """
    src, dst_webp = Path(src), Path(dst_webp)
    if shutil.which("ffmpeg") is None:
        print(
            "  [WARN]  ffmpeg not found — install it first (brew install ffmpeg)", file=sys.stderr
        )
        return None
    dst_webp.parent.mkdir(parents=True, exist_ok=True)
    # clear any old poster up front so a failed extraction can't leave a
    # stale frame behind and convert_to_webp never early-returns on it
    dst_webp.unlink(missing_ok=True)
    tmp_png = dst_webp.with_name(f"{dst_webp.stem}.tmp.png")
    vf = _scale_filter(max_dimension) if max_dimension else None
    ok = False
    for seek in (at, 0):
        tmp_png.unlink(missing_ok=True)
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            str(seek),
            "-i",
            str(src),
            "-frames:v",
            "1",
        ]
        if vf:
            cmd += ["-vf", vf]
        cmd.append(str(tmp_png))
        rc = subprocess.call(cmd)
        if rc == 0 and tmp_png.is_file():
            ok = True
            break
    if not ok:
        tmp_png.unlink(missing_ok=True)
        print(f"  [WARN]  poster extraction failed: {src}", file=sys.stderr)
        return None
    convert_to_webp(tmp_png, quality=quality, dst=dst_webp, max_dimension=None)
    tmp_png.unlink(missing_ok=True)
    if not dst_webp.is_file():
        print(f"  [WARN]  poster conversion failed: {src}", file=sys.stderr)
        return None
    return dst_webp


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="optimize-video",
        description="Transcode video(s) to web-friendly H.264 MP4 "
        "(max 1280px long edge, faststart, metadata stripped) and optionally extract "
        "a poster WebP.",
    )
    parser.add_argument(
        "paths", nargs="+", metavar="VIDEO", help="video file(s) (mp4/mov/webm/mkv)"
    )
    parser.add_argument("-o", "--output", help="output path (only with a single input)")
    parser.add_argument(
        "-y", "--force", action="store_true", help="overwrite an existing output file"
    )
    parser.add_argument(
        "--max-dimension",
        type=int,
        metavar="PX",
        help="long-edge pixel cap (0 = no scaling; default: extra.optimize_video.max_dimension)",
    )
    parser.add_argument("--crf", type=int, help="x264 CRF, lower = better/bigger (default 27)")
    parser.add_argument("--fps", type=int, help="output frame rate (0 = keep source; default 30)")
    parser.add_argument("--preset", help="x264 preset (default medium)")
    parser.add_argument("--audio-bitrate", help="AAC bitrate (default 128k)")
    parser.add_argument("--no-audio", action="store_true", help="strip the audio track")
    parser.add_argument("--poster", action="store_true", help="also extract <output>.poster.webp")
    args = parser.parse_args(argv)

    if args.output and len(args.paths) > 1:
        parser.error("-o/--output can only be used with a single input")

    cfg = video_config()
    max_dimension = args.max_dimension if args.max_dimension is not None else cfg["max_dimension"]
    if max_dimension is not None and max_dimension <= 0:
        max_dimension = None
    fps = args.fps if args.fps is not None else cfg["fps"]
    if fps is not None and fps <= 0:
        fps = None
    crf = args.crf if args.crf is not None else cfg["crf"]
    preset = args.preset or cfg["preset"]
    audio_bitrate = args.audio_bitrate or cfg["audio_bitrate"]
    quality = config_quality() or DEFAULT_WEBP_QUALITY

    failed = 0
    for raw in args.paths:
        src = Path(raw).expanduser()
        if not src.is_file():
            print(f"  [WARN]  path not found: {raw}", file=sys.stderr)
            failed += 1
            continue
        if src.suffix.lower() not in VIDEO_EXTENSIONS:
            print(
                f"  [WARN]  unsupported video type: {src.suffix} ({raw}) — "
                f"accepted: {', '.join(sorted(VIDEO_EXTENSIONS))}",
                file=sys.stderr,
            )
            failed += 1
            continue
        dst = (
            Path(args.output).expanduser() if args.output else src.with_name(f"{src.stem}-web.mp4")
        )
        if dst.exists() and not args.force:
            print(f"  [SKIP]  {dst} exists (use -y to overwrite)", file=sys.stderr)
            failed += 1
            continue
        out = transcode_video(
            src,
            dst,
            max_dimension=max_dimension,
            crf=crf,
            fps=fps,
            audio_bitrate=audio_bitrate,
            strip_audio=args.no_audio,
            preset=preset,
        )
        if out is None:
            failed += 1
            continue
        src_mb = src.stat().st_size / 1e6
        dst_mb = out.stat().st_size / 1e6
        print(f"  [VIDEO]  {src} -> {out}  ({src_mb:.1f}MB -> {dst_mb:.1f}MB)")
        if args.poster:
            poster = out.with_name(f"{out.stem}.poster.webp")
            got = extract_poster(out, poster, quality=quality, max_dimension=max_dimension)
            if got is None:
                failed += 1
            else:
                print(f"  [POSTER] {got}  ({got.stat().st_size / 1e3:.0f}KB)")

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
