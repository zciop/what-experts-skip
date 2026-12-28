import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.ffmpeg import find_ffmpeg

MAX_DURATION_S = 120


class VideoError(ValueError):
    """The video cannot be used. The message is safe to show."""


@dataclass(frozen=True)
class VideoInfo:
    duration_s: float
    width: int
    height: int
    fps: float
    size_bytes: int
    codec: str


@dataclass(frozen=True)
class Frame:
    time_s: float
    path: Path


def _run(args: list[str], ffmpeg: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [find_ffmpeg(ffmpeg), "-hide_banner", "-nostdin", *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
        check=False,
    )


def inspect(path: Path, ffmpeg: str = "") -> VideoInfo:
    """Read the basic facts of an MP4 and refuse anything longer than two minutes."""
    if not path.is_file():
        raise VideoError("video file not found")
    if path.suffix.lower() != ".mp4":
        raise VideoError("the video must be an MP4 file")
    # With no output file ffmpeg prints the stream details and exits with an error code.
    log = _run(["-i", str(path)], ffmpeg).stderr
    duration = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", log)
    stream = re.search(r"Stream #.*?Video: (\w+).*", log)
    size = re.search(r"\b(\d{2,5})x(\d{2,5})\b", stream[0]) if stream else None
    fps = re.search(r"([\d.]+) fps", stream[0]) if stream else None
    if not (duration and stream and size and fps):
        raise VideoError("the file has no readable video")
    hours, minutes, seconds = duration.groups()
    duration_s = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    if duration_s > MAX_DURATION_S:
        raise VideoError(f"the video is {duration_s:.1f} s long; the limit is {MAX_DURATION_S} s")
    width, height = int(size[1]), int(size[2])
    if re.search(r"rotation of -?(90|270)\b", log):
        width, height = height, width
    return VideoInfo(duration_s, width, height, float(fps[1]), path.stat().st_size, stream[1])


def extract_frames(
    path: Path,
    folder: Path,
    interval_s: float = 1.0,
    max_width: int = 768,
    ffmpeg: str = "",
    start_s: float = 0,
    end_s: float = MAX_DURATION_S,
) -> list[Frame]:
    """Save still images from start_s to end_s and the exact time of each one."""
    folder.mkdir(parents=True, exist_ok=True)
    spaced = f"(isnan(prev_selected_t)+gte(t-prev_selected_t,{interval_s - 0.001}))"
    chosen = f"select='between(t,{start_s},{end_s})*{spaced}'"
    filters = f"{chosen},scale='min({max_width},iw)':-2,showinfo"
    output = str(folder / "%04d.jpg")
    result = _run(
        ["-y", "-i", str(path), "-vf", filters, "-fps_mode", "vfr", "-q:v", "3", output], ffmpeg
    )
    times = [float(t) for t in re.findall(r"pts_time:\s*(-?[\d.]+)", result.stderr)]
    files = sorted(folder.glob("*.jpg"))
    if result.returncode != 0 or not files or len(files) != len(times):
        raise VideoError("still images could not be taken from the video")
    return [Frame(t, f) for t, f in zip(times, files, strict=True)]
