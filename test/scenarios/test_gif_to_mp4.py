"""The GIF→MP4 converter keeps the GIF's exact length (incl. the final hold)."""

import importlib.util
import shutil
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_spec = importlib.util.spec_from_file_location(
    "gif_to_mp4", REPO_ROOT / "gifs" / "automation" / "gif_to_mp4.py"
)
assert _spec is not None and _spec.loader is not None
gif_to_mp4 = importlib.util.module_from_spec(_spec)
sys.modules["gif_to_mp4"] = gif_to_mp4
_spec.loader.exec_module(gif_to_mp4)


def _write_gif(path: Path, delays_ms: list) -> None:
    from PIL import Image, ImageDraw

    frames = []
    for i in range(len(delays_ms)):
        img = Image.new("RGB", (64, 32), (20 * i, 40, 80))
        ImageDraw.Draw(img).text((4, 8), f"frame {i}", fill=(255, 255, 255))
        frames.append(img)
    frames[0].save(
        path,
        save_all=True,
        append_images=frames[1:],
        duration=delays_ms,
        loop=0,
    )


def test_gif_duration_sums_frame_delays(tmp_path) -> None:
    gif = tmp_path / "a.gif"
    _write_gif(gif, [100, 200, 1500])
    assert gif_to_mp4.gif_duration(gif=gif) == pytest.approx(1.8)


def test_mp4_is_as_long_as_the_gif_including_the_last_hold(tmp_path) -> None:
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        pytest.skip("ffmpeg not installed")
    gif = tmp_path / "a.gif"
    _write_gif(gif, [100, 200, 3000])  # 3 s closing hold, like agg
    mp4 = gif_to_mp4.convert(gif=gif)
    assert mp4.exists()
    assert gif_to_mp4.mp4_duration(mp4=mp4) == pytest.approx(3.3, abs=0.06)
