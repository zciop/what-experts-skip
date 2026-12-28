"""Addresses for the test with beginners: the organiser, one participant and the grader."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.author import SettingsNow, still_response
from app.study import (
    Answers,
    FinishInput,
    Grade,
    Overview,
    Photo,
    StartInput,
    Studies,
    StudyInput,
    Trial,
)
from app.video import VideoError, clean_photo

MAX_PHOTO_BYTES = 15 * 1024 * 1024
PRIVATE = {"Cache-Control": "no-store"}


def get_studies(settings: SettingsNow) -> Studies:
    return Studies(settings.database_file)


StudiesNow = Annotated[Studies, Depends(get_studies)]
# In a header the session does not end up in server logs or the browser history.
SessionHeader = Annotated[str, Header(alias="X-Session", max_length=100)]
router = APIRouter(prefix="/api")


@router.post("/tasks/{task_id}/studies", status_code=201)
def create(task_id: str, new: StudyInput, studies: StudiesNow) -> Overview:
    return studies.overview(studies.create(task_id, new))


@router.get("/studies/{study_id}")
def overview(study_id: str, studies: StudiesNow) -> Overview:
    return studies.overview(study_id)


class More(BaseModel):
    count: int = Field(ge=1, le=20)


@router.post("/studies/{study_id}/people")
def add_people(study_id: str, more: More, studies: StudiesNow) -> Overview:
    studies.add_people(study_id, more.count)
    return studies.overview(study_id)


@router.delete("/studies/{study_id}", status_code=204)
def delete(study_id: str, studies: StudiesNow) -> None:
    studies.delete(study_id)


@router.get("/trials/{code}")
def trial(code: str, studies: StudiesNow, session: SessionHeader = "") -> Trial:
    return studies.trial(code, session)


@router.post("/trials/{code}/start")
def start(code: str, new: StartInput, studies: StudiesNow) -> Trial:
    return studies.start(code, new)


@router.post("/trials/{code}/finish")
def finish(code: str, new: FinishInput, studies: StudiesNow) -> Trial:
    return studies.finish(code, new)


@router.put("/trials/{code}/answers")
def answers(code: str, body: Answers, studies: StudiesNow, session: SessionHeader = "") -> Trial:
    return studies.answer(code, session, body)


@router.put("/trials/{code}/photos/{name}")
async def photo(
    code: str,
    name: Photo,
    request: Request,
    studies: StudiesNow,
    settings: SettingsNow,
    session: SessionHeader = "",
) -> Trial:
    studies.check_photo(code, session)
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_PHOTO_BYTES:
            raise HTTPException(413, "photo_too_large")
    try:
        clean = await run_in_threadpool(clean_photo, bytes(data), settings.ffmpeg_path)
    except VideoError as error:
        raise HTTPException(422, "photo_unreadable") from error
    return studies.save_photo(code, session, name, clean)


@router.delete("/trials/{code}", status_code=204)
def withdraw(code: str, studies: StudiesNow, session: SessionHeader = "") -> None:
    studies.withdraw(code, session)


# A video element cannot send headers, so these two take the session from the address.
SessionQuery = Annotated[str, Query(max_length=100)]


@router.get("/trials/{code}/video")
def trial_video(
    code: str, session: SessionQuery, studies: StudiesNow, settings: SettingsNow
) -> FileResponse:
    name, _ = studies.media(code, session)
    path = settings.media_folder / name
    return FileResponse(path, media_type="video/mp4", headers=PRIVATE)


@router.get("/trials/{code}/still/{time_ms}")
def trial_still(
    code: str, time_ms: int, session: SessionQuery, studies: StudiesNow, settings: SettingsNow
) -> FileResponse:
    name, guide = studies.media(code, session)
    return still_response(settings, name, guide, time_ms)


@router.get("/grading/{key}")
def grading(key: str, studies: StudiesNow) -> dict:
    return studies.grading(key)


@router.get("/grading/{key}/{ref}/{name}")
def grading_photo(key: str, ref: str, name: Photo, studies: StudiesNow) -> Response:
    return Response(studies.photo(key, ref, name), media_type="image/jpeg", headers=PRIVATE)


class GradeInput(BaseModel):
    grade: Literal["complete", "incomplete", "unclear"]


@router.post("/grading/{key}/{ref}")
def grade(key: str, ref: str, body: GradeInput, studies: StudiesNow) -> dict:
    chosen: Grade = body.grade
    return studies.grade(key, ref, chosen)
