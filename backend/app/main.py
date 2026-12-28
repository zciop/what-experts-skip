import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import author, trials
from app.author import SettingsNow, get_settings
from app.config import REPO_ROOT
from app.db import connect
from app.ffmpeg import ffmpeg_works
from app.study import Studies
from app.tasks import TaskError, Tasks

FRONTEND = REPO_ROOT / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = app.dependency_overrides.get(get_settings, get_settings)()
    Tasks(settings.database_file).fail_interrupted()
    Studies(settings.database_file).delete_old_photos()
    yield


app = FastAPI(title="What Experts Skip", lifespan=lifespan)
app.include_router(author.router)
app.include_router(trials.router)


@app.exception_handler(LookupError)
def not_found(request: Request, error: LookupError) -> JSONResponse:
    return JSONResponse({"detail": "not_found"}, 404)


@app.exception_handler(TaskError)
def refused(request: Request, error: TaskError) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, 409)


class Status(BaseModel):
    database: bool
    ffmpeg: bool
    # Only says that a key exists. It has not been tried against the API.
    api_key_set: bool
    model: str


@app.get("/api/status")
def status(settings: SettingsNow) -> Status:
    try:
        with connect(settings.database_file) as connection:
            connection.execute("SELECT 1")
        database = True
    except (OSError, sqlite3.Error):
        database = False
    return Status(
        database=database,
        ffmpeg=ffmpeg_works(settings.ffmpeg_path),
        api_key_set=settings.has_api_key,
        model=settings.nebius_model,
    )


# After "npm run build" one program serves the screens and the API.
if FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
