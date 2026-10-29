"""Convert a demo GIF to a constant-frame-rate MP4 of exactly the same length.

Why this exists: a plain ``ffmpeg -i x.gif x.mp4`` writes a variable-frame-rate
file whose last frame only lasts one nominal frame interval, so the GIF's
closing hold (agg's ``--last-frame-duration``, 3 s) is lost as soon as the
file is re-timed, e.g. by the ``fps`` filter in ``stitch_full_path.py``.  The
stitched video then ends up seconds shorter than the sum of its parts and
every later marker drifts.  Applying ``fps`` while *decoding the GIF* keeps
the per-frame delays (the GIF demuxer knows them), so the MP4 is constant
frame rate and as long as the GIF.  The result is verified against the GIF's
frame delays and the conversion fails loudly on any mismatch.

    python -m gifs.automation.gif_to_mp4 demo.gif [demo.mp4]
"""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

TARGET_FPS = 25
# ffprobe reports the container duration to the millisecond; one frame of
# slack covers the rounding of the final frame to the 25 fps grid.
TOLERANCE_SECONDS = 1.0 / TARGET_FPS + 0.02


def gif_duration(*, gif: Path) -> float:
    """Sum of the GIF's frame delays in seconds."""
    from PIL import Image

    total_ms = 0
    with Image.open(gif) as img:
        try:
            while True:
                total_ms += int(img.info.get("duration", 100))
                img.seek(img.tell() + 1)
        except EOFError:
            pass
    return total_ms / 1000.0


def mp4_duration(*, mp4: Path) -> float:
    """Container duration in seconds (ffprobe)."""
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(mp4),
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    return float(out)


def convert(
    *, gif: Path, mp4: Path | None = None, fps: int = TARGET_FPS
) -> Path:
    """Write *mp4* (default: next to *gif*) and verify its length."""
    mp4 = mp4 or gif.with_suffix(".mp4")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(gif),
            "-vf",
            f"fps={fps},scale=trunc(iw/2)*2:trunc(ih/2)*2",
            "-c:v",
            "libx264",
            "-crf",
            "23",
            "-preset",
            "medium",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(mp4),
        ],
        check=True,
    )
    expected = gif_duration(gif=gif)
    actual = mp4_duration(mp4=mp4)
    if abs(actual - expected) > TOLERANCE_SECONDS:
        raise RuntimeError(
            f"{mp4.name} is {actual:.2f}s but {gif.name} plays for "
            f"{expected:.2f}s; the markers would drift. Check ffmpeg's GIF "
            "demuxer / the fps filter."
        )
    return mp4


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("gif", type=Path)
    parser.add_argument("mp4", type=Path, nargs="?")
    args = parser.parse_args(argv)
    out = convert(gif=args.gif, mp4=args.mp4)
    print(f"  {out} ({mp4_duration(mp4=out):.2f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
