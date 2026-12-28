import subprocess
from pathlib import Path

from app.ffmpeg import find_ffmpeg
from evals.bench.data import Bench, Item

VIDEO_TYPES = (".mp4", ".mov", ".mkv", ".webm", ".avi")


def find_original(folder: Path, recording_id: str) -> Path | None:
    """Originals are named after their recording. A camera suffix such as 1_7_360p is fine."""
    names = [p for p in sorted(folder.glob("*")) if p.suffix.lower() in VIDEO_TYPES]
    exact = [p for p in names if p.stem == recording_id]
    # Without the exact rule, recording 1_7 could pick up a file of recording 1_70.
    return next(iter(exact or [p for p in names if p.stem.startswith(f"{recording_id}_")]), None)


def cut(original: Path, target: Path, item: Item, ffmpeg: str = "") -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part.mp4")
    command = [find_ffmpeg(ffmpeg), "-v", "error", "-nostdin", "-y"]
    command += ["-ss", str(item.start_s), "-i", str(original), "-t", str(item.length_s)]
    # Encode again so the clip starts exactly on time. Sound is not needed and may hold speech.
    command += ["-an", "-vf", "scale=-2:'min(720,ih)'", "-c:v", "libx264", "-crf", "26"]
    command += ["-pix_fmt", "yuv420p", "-movflags", "+faststart", str(partial)]
    subprocess.run(command, check=True, timeout=600)
    partial.replace(target)


def cut_all(bench: Bench, originals: Path, ffmpeg: str = "") -> tuple[int, list[str]]:
    """Cut every clip that does not exist yet. Returns the number made and what is missing."""
    made, missing = 0, []
    for item in bench.manifest().items:
        if bench.clip(item).is_file():
            continue
        original = find_original(originals / item.dataset, item.recording_id)
        if original is None:
            missing.append(f"{item.dataset}/{item.recording_id}")
            continue
        cut(original, bench.clip(item), item, ffmpeg)
        made += 1
    return made, missing
