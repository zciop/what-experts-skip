"""Everything the author can do. The task id is a secret link, the guide id is for readers."""

import secrets
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from app.analysis import analyze
from app.config import Settings
from app.study import Studies
from app.tasks import Change, Decision, Guide, TaskInput, Tasks, TaskView
from app.video import MAX_DURATION_S, VideoError, inspect, prepare_clip, probe
from app.video import still as make_still

# Converting a video keeps a processor busy, so only a few run at the same time.
CONVERTING = threading.BoundedSemaphore(2)
SPARE_DISK_BYTES = 500 * 1024 * 1024


def get_settings() -> Settings:
    return Settings()


SettingsNow = Annotated[Settings, Depends(get_settings)]


def get_tasks(settings: SettingsNow) -> Tasks:
    return Tasks(settings.database_file)


TasksNow = Annotated[Tasks, Depends(get_tasks)]
router = APIRouter(prefix="/api")


def clean_up(settings: Settings) -> None:
    """Delete what is past its time. Runs at the start and when something new is made."""
    # Creates the tables of the test, which keep their tasks from being deleted.
    Studies(settings.database_file).delete_old_photos()
    for name in Tasks(settings.database_file).delete_old(settings.task_days):
        delete_media(settings, name)


@router.post("/tasks", status_code=201)
def create(new: TaskInput, tasks: TasksNow, settings: SettingsNow) -> TaskView:
    clean_up(settings)
    return tasks.create(new)


@router.get("/tasks/{task_id}")
def read(task_id: str, tasks: TasksNow) -> TaskView:
    return tasks.view(task_id)


@router.delete("/tasks/{task_id}", status_code=204)
def delete(task_id: str, tasks: TasksNow, settings: SettingsNow) -> None:
    name = tasks.delete(task_id)
    if name:
        delete_media(settings, name)


def _convert(
    settings: Settings, upload: Path, target: Path, start_s: float, length_s: float | None
) -> float:
    """Returns the length of the finished clip."""
    with CONVERTING:
        return _convert_now(settings, upload, target, start_s, length_s)


def _convert_now(
    settings: Settings, upload: Path, target: Path, start_s: float, length_s: float | None
) -> float:
    whole = probe(upload, settings.ffmpeg_path)
    if length_s is None and whole.duration_s > MAX_DURATION_S:
        raise HTTPException(422, "video_too_long")
    if start_s >= whole.duration_s:
        raise HTTPException(422, "video_unreadable")
    prepare_clip(
        upload, target, start_s, length_s or MAX_DURATION_S, settings.ffmpeg_path, only_mp4=True
    )
    return inspect(target, settings.ffmpeg_path).duration_s


@router.put("/tasks/{task_id}/video")
async def upload_video(
    task_id: str,
    request: Request,
    tasks: TasksNow,
    settings: SettingsNow,
    start_s: Annotated[float, Query(ge=0, allow_inf_nan=False)] = 0,
    length_s: Annotated[float | None, Query(gt=0, le=MAX_DURATION_S)] = None,
) -> TaskView:
    """The body is the file itself. A long video needs length_s, chosen by the author."""
    tasks.check_open(task_id)
    media = settings.media_folder
    media.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(media).free < SPARE_DISK_BYTES:
        raise HTTPException(507, "server_full")
    # A new name each time, so a video that is being played is never overwritten.
    name = f"{secrets.token_hex(16)}.mp4"
    with tempfile.TemporaryDirectory(dir=media, ignore_cleanup_errors=True) as folder:
        upload = Path(folder) / "upload.mp4"
        size = 0
        with upload.open("wb") as file:
            async for chunk in request.stream():
                size += len(chunk)
                if size > settings.max_upload_mb * 1024 * 1024:
                    raise HTTPException(413, "video_too_large")
                file.write(chunk)
        try:
            duration_s = await run_in_threadpool(
                _convert, settings, upload, media / name, start_s, length_s
            )
            old = tasks.set_video(task_id, name, duration_s)
        except VideoError as error:
            (media / name).unlink(missing_ok=True)
            raise HTTPException(422, "video_unreadable") from error
        except BaseException:
            (media / name).unlink(missing_ok=True)
            raise
    if old:
        delete_media(settings, old)
    return tasks.view(task_id)


@router.get("/tasks/{task_id}/video")
def task_video(task_id: str, tasks: TasksNow, settings: SettingsNow) -> FileResponse:
    return FileResponse(settings.media_folder / tasks.video(task_id)[0], media_type="video/mp4")


@router.post("/tasks/{task_id}/analyze", status_code=202)
def start(
    task_id: str, background: BackgroundTasks, tasks: TasksNow, settings: SettingsNow
) -> TaskView:
    tasks.start(task_id, settings.live_runs_per_day if settings.has_api_key else None)
    background.add_task(analyze, settings, task_id)
    return tasks.view(task_id)


@router.put("/tasks/{task_id}/answers/{candidate_id}")
def answer(task_id: str, candidate_id: str, decision: Decision, tasks: TasksNow) -> TaskView:
    return tasks.answer(task_id, candidate_id, decision)


@router.put("/tasks/{task_id}/changes/{candidate_id}")
def change(task_id: str, candidate_id: str, change: Change, tasks: TasksNow) -> TaskView:
    return tasks.change(task_id, candidate_id, change)


@router.post("/tasks/{task_id}/publish")
def publish(task_id: str, tasks: TasksNow) -> TaskView:
    return tasks.publish(task_id)


class GuideView(Guide):
    version: int
    has_video: bool


@router.get("/guides/{guide_id}")
def guide(guide_id: str, tasks: TasksNow) -> GuideView:
    content, version, video = tasks.guide(guide_id)
    return GuideView(**content.model_dump(), version=version, has_video=bool(video))


def still_response(settings: Settings, name: str, guide: Guide, time_ms: int) -> FileResponse:
    """Only the middle of a scene in the guide, so nobody can make the server cut others."""
    middles = {sum(p.clip_ms) // 2 for s in guide.steps for p in s.parts if p.clip_ms}
    if time_ms not in middles:
        raise LookupError("still")
    video = settings.media_folder / name
    picture = video.with_suffix(f".{time_ms}.jpg")
    if not picture.is_file():
        make_still(video, picture, time_ms / 1000, settings.ffmpeg_path)
    return FileResponse(picture, media_type="image/jpeg")


def delete_media(settings: Settings, name: str) -> None:
    video = settings.media_folder / name
    for path in [video, *settings.media_folder.glob(f"{video.stem}.*.jpg")]:
        path.unlink(missing_ok=True)


@router.get("/guides/{guide_id}/still/{time_ms}")
def guide_still(
    guide_id: str, time_ms: int, tasks: TasksNow, settings: SettingsNow
) -> FileResponse:
    guide, _, name = tasks.guide(guide_id)
    if not name:
        raise LookupError("video")
    return still_response(settings, name, guide, time_ms)


@router.get("/guides/{guide_id}/video")
def guide_video(guide_id: str, tasks: TasksNow, settings: SettingsNow) -> FileResponse:
    _, _, name = tasks.guide(guide_id)
    if not name:
        raise LookupError("video")
    return FileResponse(settings.media_folder / name, media_type="video/mp4")
