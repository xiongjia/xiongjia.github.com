"""Unit tests for scripts/optimize_video.py — ffmpeg argv construction,
config resolution, poster extraction and CLI behaviour.

ffmpeg is mocked (no external binary needed); one integration test runs a
real ffmpeg transcode when the binary is available (skipped in CI images
without ffmpeg).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import scripts.optimize_video as ov  # noqa: E402


class TestFfmpegCmd:
    def test_defaults(self, tmp_path):
        cmd = ov._ffmpeg_cmd(
            tmp_path / "in.mov",
            tmp_path / "out.mp4",
            max_dimension=1280,
            crf=27,
            fps=30,
            audio_bitrate="128k",
            strip_audio=False,
            preset="medium",
        )
        assert cmd[0] == "ffmpeg"
        assert cmd[cmd.index("-i") + 1] == str(tmp_path / "in.mov")
        vf = cmd[cmd.index("-vf") + 1]
        assert "min(iw,1280)" in vf and "min(ih,1280)" in vf
        assert "force_original_aspect_ratio=decrease" in vf
        assert "fps=30" in vf
        assert cmd[cmd.index("-c:v") + 1] == "libx264"
        assert cmd[cmd.index("-crf") + 1] == "27"
        assert cmd[cmd.index("-pix_fmt") + 1] == "yuv420p"
        assert cmd[cmd.index("-c:a") + 1] == "aac"
        assert cmd[cmd.index("-b:a") + 1] == "128k"
        assert cmd[cmd.index("-map_metadata") + 1] == "-1"
        assert cmd[cmd.index("-movflags") + 1] == "+faststart"
        assert cmd[-1] == str(tmp_path / "out.mp4")

    def test_strip_audio_and_no_scaling_no_fps(self, tmp_path):
        cmd = ov._ffmpeg_cmd(
            tmp_path / "in.mp4",
            tmp_path / "out.mp4",
            max_dimension=None,
            crf=29,
            fps=None,
            audio_bitrate="128k",
            strip_audio=True,
            preset="slow",
        )
        assert "-vf" not in cmd
        assert "-an" in cmd
        assert "-c:a" not in cmd
        assert cmd[cmd.index("-preset") + 1] == "slow"
        assert cmd[cmd.index("-crf") + 1] == "29"


class TestVideoConfig:
    def test_defaults_when_absent(self, monkeypatch):
        monkeypatch.setattr(ov, "load_extra", lambda *a, **k: {})
        cfg = ov.video_config()
        assert cfg == {
            "max_dimension": 1280,
            "crf": 27,
            "fps": 30,
            "audio_bitrate": "128k",
            "preset": "medium",
            "max_size_mb": 20.0,
        }

    def test_reads_values_and_zero_disables_filters(self, monkeypatch):
        monkeypatch.setattr(
            ov,
            "load_extra",
            lambda *a, **k: {
                "max_dimension": 0,
                "fps": "0",
                "crf": 29,
                "audio_bitrate": "96k",
                "preset": "fast",
                "max_size_mb": "12.5",
            },
        )
        cfg = ov.video_config()
        assert cfg["max_dimension"] is None
        assert cfg["fps"] is None
        assert cfg["crf"] == 29
        assert cfg["audio_bitrate"] == "96k"
        assert cfg["preset"] == "fast"
        assert cfg["max_size_mb"] == 12.5

    def test_invalid_values_warn_and_fall_back(self, monkeypatch, capsys):
        monkeypatch.setattr(
            ov,
            "load_extra",
            lambda *a, **k: {"crf": True, "max_dimension": -5, "max_size_mb": "nan"},
        )
        cfg = ov.video_config()
        assert cfg["crf"] == ov.DEFAULT_CRF
        assert cfg["max_dimension"] == ov.DEFAULT_MAX_DIMENSION
        assert cfg["max_size_mb"] == ov.DEFAULT_MAX_SIZE_MB
        assert "invalid crf" in capsys.readouterr().err


class TestTranscodeVideo:
    @pytest.fixture()
    def fake_ffmpeg(self, monkeypatch, tmp_path):
        calls = []

        def _fake_which(_):
            return "/usr/bin/ffmpeg"

        def _fake_call(cmd, **kwargs):
            calls.append(cmd)
            Path(cmd[-1]).write_bytes(b"MP4DATA")
            return 0

        monkeypatch.setattr(ov.shutil, "which", _fake_which)
        monkeypatch.setattr(ov.subprocess, "call", _fake_call)
        return calls

    def test_success_writes_atomically(self, fake_ffmpeg, tmp_path):
        src = tmp_path / "in.mov"
        src.write_bytes(b"SRC")
        dst = tmp_path / "out" / "clip.mp4"
        out = ov.transcode_video(src, dst, max_dimension=1280, crf=27, fps=30)
        assert out == dst
        assert dst.read_bytes() == b"MP4DATA"
        assert not (dst.parent / "clip.tmp.mp4").exists()
        assert fake_ffmpeg[0][-1].endswith("clip.tmp.mp4")

    def test_failure_cleans_temp(self, monkeypatch, tmp_path):
        src = tmp_path / "in.mov"
        src.write_bytes(b"SRC")
        dst = tmp_path / "clip.mp4"
        monkeypatch.setattr(ov.shutil, "which", lambda _: "/usr/bin/ffmpeg")
        monkeypatch.setattr(
            ov.subprocess,
            "call",
            lambda cmd, **k: Path(cmd[-1]).write_bytes(b"PARTIAL") or 1,
        )
        assert ov.transcode_video(src, dst) is None
        assert not dst.exists()
        assert not (tmp_path / "clip.tmp.mp4").exists()

    def test_missing_ffmpeg(self, monkeypatch, tmp_path, capsys):
        monkeypatch.setattr(ov.shutil, "which", lambda _: None)
        assert ov.transcode_video(tmp_path / "in.mov", tmp_path / "out.mp4") is None
        assert "ffmpeg not found" in capsys.readouterr().err


class TestExtractPoster:
    def test_success_and_retry_at_zero(self, monkeypatch, tmp_path, capsys):
        from PIL import Image

        seeks = []

        def _fake_call(cmd, **kwargs):
            seeks.append(cmd[cmd.index("-ss") + 1])
            out_png = Path(cmd[-1])
            if seeks[-1] == "1.0":
                return 1  # seek past the end (very short clip)
            Image.new("RGB", (8, 4), "red").save(out_png)
            return 0

        monkeypatch.setattr(ov.shutil, "which", lambda _: "/usr/bin/ffmpeg")
        monkeypatch.setattr(ov.subprocess, "call", _fake_call)
        dst = tmp_path / "poster.webp"
        out = ov.extract_poster(tmp_path / "clip.mp4", dst, at=1.0)
        assert out == dst and dst.is_file()
        assert seeks == ["1.0", "0"]
        assert not (tmp_path / "poster.tmp.png").exists()

    def test_failure_returns_none(self, monkeypatch, tmp_path, capsys):
        monkeypatch.setattr(ov.shutil, "which", lambda _: "/usr/bin/ffmpeg")
        monkeypatch.setattr(ov.subprocess, "call", lambda cmd, **k: 1)
        assert ov.extract_poster(tmp_path / "clip.mp4", tmp_path / "poster.webp") is None
        assert "poster extraction failed" in capsys.readouterr().err


class TestCli:
    def test_missing_input_returns_1(self, capsys):
        assert ov.main(["/nope/missing.mp4"]) == 1
        assert "path not found" in capsys.readouterr().err

    def test_unsupported_extension_returns_1(self, tmp_path, capsys):
        src = tmp_path / "x.txt"
        src.write_text("x")
        assert ov.main([str(src)]) == 1
        assert "unsupported video type" in capsys.readouterr().err

    def test_skips_existing_output_without_force(self, monkeypatch, tmp_path, capsys):
        src = tmp_path / "clip.mov"
        src.write_bytes(b"SRC")
        (tmp_path / "clip-web.mp4").write_bytes(b"OLD")
        monkeypatch.setattr(
            ov,
            "video_config",
            lambda: {
                "max_dimension": 1280,
                "crf": 27,
                "fps": 30,
                "audio_bitrate": "128k",
                "preset": "medium",
                "max_size_mb": 20.0,
            },
        )
        called = []
        monkeypatch.setattr(ov, "transcode_video", lambda *a, **k: called.append(1))
        assert ov.main([str(src)]) == 1
        assert called == []
        assert "exists" in capsys.readouterr().err

    def test_output_flag_multiple_inputs_rejected(self, tmp_path):
        with pytest.raises(SystemExit) as exc:
            ov.main(
                [str(tmp_path / "a.mp4"), str(tmp_path / "b.mp4"), "-o", str(tmp_path / "x.mp4")]
            )
        assert exc.value.code == 2

    def test_success_transcodes_and_poster(self, monkeypatch, tmp_path, capsys):
        src = tmp_path / "clip.mov"
        src.write_bytes(b"SRC" * 100)
        dst = tmp_path / "out" / "clip-web.mp4"
        monkeypatch.setattr(
            ov,
            "video_config",
            lambda: {
                "max_dimension": 1280,
                "crf": 27,
                "fps": 30,
                "audio_bitrate": "128k",
                "preset": "medium",
                "max_size_mb": 20.0,
            },
        )

        def _fake_transcode(s, d, **k):
            d.parent.mkdir(parents=True, exist_ok=True)
            d.write_bytes(b"MP4")
            return d

        def _fake_poster(s, d, **k):
            d.write_bytes(b"WEBP")
            return d

        monkeypatch.setattr(ov, "transcode_video", _fake_transcode)
        monkeypatch.setattr(ov, "extract_poster", _fake_poster)
        monkeypatch.setattr(ov, "config_quality", lambda: 85)
        assert ov.main([str(src), "-o", str(dst), "--poster"]) == 0
        assert dst.is_file()
        assert (dst.parent / "clip-web.poster.webp").is_file()


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_real_ffmpeg_transcode_and_poster(tmp_path):
    """Integration: encode a tiny synthetic clip and transcode it for real."""
    src = tmp_path / "tiny.mov"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=10:duration=1",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(src),
        ],
        check=True,
        capture_output=True,
    )
    dst = tmp_path / "out.mp4"
    assert ov.transcode_video(src, dst, max_dimension=1280, crf=28, fps=10) == dst
    assert dst.is_file() and dst.stat().st_size > 0
    poster = tmp_path / "poster.webp"
    assert ov.extract_poster(dst, poster) == poster
    assert poster.is_file() and poster.stat().st_size > 0


def test_poster_honors_disabled_max_dimension(monkeypatch, tmp_path, capsys):
    """--max-dimension 0 disables scaling for the video AND its poster."""
    src = tmp_path / "clip.mov"
    src.write_bytes(b"SRC")
    dst = tmp_path / "clip-web.mp4"
    seen = {}

    def _fake_transcode(s, d, **k):
        d.write_bytes(b"MP4")
        return d

    def _fake_poster(s, d, **k):
        seen["max_dimension"] = k.get("max_dimension")
        d.write_bytes(b"WEBP")
        return d

    monkeypatch.setattr(
        ov,
        "video_config",
        lambda: {
            "max_dimension": 1280,
            "crf": 27,
            "fps": 30,
            "audio_bitrate": "128k",
            "preset": "medium",
            "max_size_mb": 20.0,
        },
    )
    monkeypatch.setattr(ov, "transcode_video", _fake_transcode)
    monkeypatch.setattr(ov, "extract_poster", _fake_poster)
    monkeypatch.setattr(ov, "config_quality", lambda: 85)
    assert ov.main([str(src), "-o", str(dst), "--poster", "--max-dimension", "0"]) == 0
    assert seen["max_dimension"] is None


def test_extract_poster_removes_stale_target(monkeypatch, tmp_path):
    """A pre-existing poster must be replaced by the fresh frame, not skipped
    by convert_to_webp's 'already exists and is not larger' early return."""
    from PIL import Image

    def _fake_call(cmd, **kwargs):
        Image.new("RGB", (8, 4), "blue").save(Path(cmd[-1]))
        return 0

    seen = {}

    def _fake_convert(src, *, quality, dst, max_dimension=None):
        seen["existed_at_convert"] = dst.exists()
        Image.open(src).save(dst, "WEBP")
        return dst

    monkeypatch.setattr(ov.shutil, "which", lambda _: "/usr/bin/ffmpeg")
    monkeypatch.setattr(ov.subprocess, "call", _fake_call)
    monkeypatch.setattr(ov, "convert_to_webp", _fake_convert)
    poster = tmp_path / "poster.webp"
    poster.write_bytes(b"STALE")
    assert ov.extract_poster(tmp_path / "clip.mp4", poster) == poster
    assert seen["existed_at_convert"] is False
