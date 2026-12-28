"""A finished task that works without a login, a key or the model.

example/example.json holds the saved questions. While it is MOCK, a drawn test picture stands in
for the video. To save a real one:

    uv run --project backend python -m app.example <task id> --i-may-publish-this-video
"""

import argparse
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.author import SettingsNow, TasksNow, clean_up
from app.config import REPO_ROOT, Settings
from app.engine.manual import split_steps
from app.engine.models import Step
from app.ffmpeg import find_ffmpeg
from app.tasks import Example, TaskError, Tasks, TaskView

FOLDER = REPO_ROOT / "example"
# The first visitors may ask for the video at the same time.
PREPARING = threading.Lock()
router = APIRouter(prefix="/api/example")


def load() -> Example:
    return Example.model_validate_json((FOLDER / "example.json").read_text(encoding="utf-8"))


def _video(settings: Settings, example: Example) -> str:
    """Put the video next to the others. The name changes when the saved example changes."""
    source = FOLDER / "video.mp4"
    if not source.is_file() and not example.result.mock:
        raise LookupError("example video")
    kind = f"saved-{source.stat().st_size}" if source.is_file() else "mock"
    target = settings.media_folder / f"example-{kind}.mp4"
    with PREPARING:
        if not target.is_file():
            _prepare(settings, source, target, example.duration_s)
    return target.name


def _prepare(settings: Settings, source: Path, target: Path, duration_s: float) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part.mp4")
    if source.is_file():
        shutil.copyfile(source, partial)
    else:
        picture = f"testsrc=size=640x360:rate=10:duration={duration_s}"
        command = [find_ffmpeg(settings.ffmpeg_path), "-v", "error", "-nostdin", "-y"]
        command += ["-f", "lavfi", "-i", picture, "-pix_fmt", "yuv420p", str(partial)]
        subprocess.run(command, check=True, timeout=60)
    partial.replace(target)


class ExampleView(BaseModel):
    title: str
    success_rule: str
    steps: list[Step]
    question: str | None
    step_id: str | None
    clip_ms: tuple[int, int] | None
    questions: int
    mock: bool
    model: str
    answered_at: str


@router.get("")
def show() -> ExampleView:
    example = load()
    first = next(iter(example.result.candidates), None)
    seen = {o.observation_id: (o.start_ms, o.end_ms) for o in example.result.observations}
    return ExampleView(
        title=example.title,
        success_rule=example.success_rule,
        steps=split_steps(example.manual),
        question=first and first.question,
        step_id=first and first.step_id,
        clip_ms=first and seen.get(first.observation_id),
        questions=len(example.result.candidates),
        mock=example.result.mock,
        model=example.result.model,
        answered_at=example.answered_at,
    )


@router.get("/video")
def video(settings: SettingsNow) -> FileResponse:
    return FileResponse(
        settings.media_folder / _video(settings, load()),
        media_type="video/mp4",
    )


@router.post("", status_code=201)
def start(tasks: TasksNow, settings: SettingsNow) -> TaskView:
    clean_up(settings)
    example = load()
    return tasks.copy_example(example, _video(settings, example))


def save(settings: Settings, task_id: str, folder: Path = FOLDER) -> None:
    example, name = Tasks(settings.database_file).example_from(task_id)
    folder.mkdir(exist_ok=True)
    if example.result.mock:
        # A made-up result never needs a real video next to it.
        (folder / "video.mp4").unlink(missing_ok=True)
    else:
        shutil.copyfile(settings.media_folder / name, folder / "video.mp4")
    text = example.model_dump_json(indent=2) + "\n"
    (folder / "example.json").write_text(text, encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.example")
    parser.add_argument("task_id", help="the last part of the address of the author page")
    parser.add_argument("--i-may-publish-this-video", action="store_true", required=True)
    args = parser.parse_args()
    try:
        save(Settings(), args.task_id)
    except (LookupError, TaskError) as error:
        print(f"Stopped: {type(error).__name__} {error}", file=sys.stderr)
        return 1
    print(f"Saved in {FOLDER}. Look at the video once more before you commit it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
