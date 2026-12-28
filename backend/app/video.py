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


def _run(args: list[str], ffmpeg: str, timeout_s: float = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [find_ffmpeg(ffmpeg), "-hide_banner", "-nostdin", *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_s,
        check=False,
    )


def probe(path: Path, ffmpeg: str = "") -> VideoInfo:
    """Read the basic facts of an MP4 of any length."""
    if not path.is_file():
        raise VideoError("video file not found")
    if path.suffix.lower() != ".mp4":
        raise VideoError("the video must be an MP4 file")
    # With no output file ffmpeg prints the stream details and exits with an error code.
    # Naming the format stops ffmpeg from opening a playlist that points somewhere else.
    log = _run(["-f", "mov", "-i", str(path)], ffmpeg).stderr
    duration = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", log)
    stream = re.search(r"Stream #.*?Video: (\w+).*", log)
    size = re.search(r"\b(\d{2,5})x(\d{2,5})\b", stream[0]) if stream else None
    fps = re.search(r"([\d.]+) fps", stream[0]) if stream else None
    if not (duration and stream and size and fps):
        raise VideoError("the file has no readable video")
    hours, minutes, seconds = duration.groups()
    duration_s = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    width, height = int(size[1]), int(size[2])
    if re.search(r"rotation of -?(90|270)\b", log):
        width, height = height, width
    return VideoInfo(duration_s, width, height, float(fps[1]), path.stat().st_size, stream[1])


def inspect(path: Path, ffmpeg: str = "") -> VideoInfo:
    """Read the basic facts of an MP4 and refuse anything longer than two minutes."""
    info = probe(path, ffmpeg)
    if info.duration_s > MAX_DURATION_S:
        raise VideoError(
            f"the video is {info.duration_s:.1f} s long; the limit is {MAX_DURATION_S} s"
        )
    return info


def prepare_clip(
    source: Path, target: Path, start_s: float, length_s: float, ffmpeg: str = "", only_mp4=False
) -> None:
    """Save a part of a video as an MP4 that browsers can play and one request can hold.

    Two minutes at 620 kbit/s are about 9.3 MB, or 12.4 million characters in base64. Sound,
    location and other file details are removed.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part.mp4")
    args = ["-v", "error", "-y", *(["-f", "mov"] if only_mp4 else [])]
    args += ["-ss", str(start_s), "-i", str(source), "-t", str(min(length_s, MAX_DURATION_S))]
    args += ["-map", "0:v:0", "-map_metadata", "-1", "-map_chapters", "-1"]
    args += ["-vf", "scale='min(1280,iw)':'min(1280,ih)':force_original_aspect_ratio=decrease"]
    args[-1] += ":force_divisible_by=2,fps='min(30,source_fps)'"
    args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "25", "-pix_fmt", "yuv420p"]
    args += ["-maxrate", "620k", "-bufsize", "620k", "-movflags", "+faststart", str(partial)]
    try:
        result = _run(args, ffmpeg, 600)
        if result.returncode != 0:
            raise VideoError("the video could not be converted")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)


def still(video: Path, target: Path, time_s: float, ffmpeg: str = "") -> None:
    """Save one picture of the video."""
    partial = target.with_suffix(".part.jpg")
    args = ["-v", "error", "-y", "-ss", str(time_s), "-i", str(video), "-frames:v", "1"]
    try:
        _run([*args, "-q:v", "3", str(partial)], ffmpeg)
        if not partial.is_file():
            raise VideoError("no picture at this time")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)


def clean_photo(data: bytes, ffmpeg: str = "") -> bytes:
    """Return a new JPEG without location, device or other details. Refuse anything else."""
    kinds = {b"\xff\xd8\xff": "jpeg_pipe", b"\x89PNG": "png_pipe"}
    kind = next((k for start, k in kinds.items() if data.startswith(start)), None)
    if kind is None:
        raise VideoError("the photo must be a JPEG or PNG file")
    args = [find_ffmpeg(ffmpeg), "-v", "error", "-f", kind, "-i", "pipe:0", "-map_metadata", "-1"]
    args += ["-vf", "scale='min(1600,iw)':'min(1600,ih)':force_original_aspect_ratio=decrease"]
    args += ["-frames:v", "1", "-q:v", "4", "-f", "mjpeg", "pipe:1"]
    result = subprocess.run(args, input=data, capture_output=True, timeout=60, check=False)
    if result.returncode != 0 or not result.stdout.startswith(b"\xff\xd8\xff"):
        raise VideoError("the photo could not be read")
    return result.stdout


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
