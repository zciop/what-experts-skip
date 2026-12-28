from pathlib import Path

from app.video import prepare_clip
from evals.bench.data import Bench

VIDEO_TYPES = (".mp4", ".mov", ".mkv", ".webm", ".avi")


def find_original(folder: Path, recording_id: str) -> Path | None:
    """Originals are named after their recording. A camera suffix such as 1_7_360p is fine."""
    names = [p for p in sorted(folder.glob("*")) if p.suffix.lower() in VIDEO_TYPES]
    exact = [p for p in names if p.stem == recording_id]
    # Without the exact rule, recording 1_7 could pick up a file of recording 1_70.
    return next(iter(exact or [p for p in names if p.stem.startswith(f"{recording_id}_")]), None)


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
        prepare_clip(original, bench.clip(item), item.start_s, item.length_s, ffmpeg)
        made += 1
    return made, missing
