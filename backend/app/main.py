import asyncio
import logging
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.base import RequestResponseEndpoint

from app import author, example, trials
from app.author import SettingsNow, clean_up, get_settings
from app.config import REPO_ROOT, Settings
from app.db import connect
from app.ffmpeg import ffmpeg_works
from app.tasks import TaskError, Tasks

FRONTEND = REPO_ROOT / "frontend" / "dist"


CLEAN_EVERY_S = 3600


async def _keep_clean(settings: Settings) -> None:
    """Keeps the promised dates even when nobody visits."""
    while True:
        await asyncio.sleep(CLEAN_EVERY_S)
        try:
            await asyncio.to_thread(clean_up, settings)
        except Exception:
            logging.getLogger("uvicorn.error").exception("Cleaning up failed. Trying again later.")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = app.dependency_overrides.get(get_settings, get_settings)()
    Tasks(settings.database_file).fail_interrupted()
    clean_up(settings)
    cleaning = asyncio.create_task(_keep_clean(settings))
    yield
    cleaning.cancel()


# The built-in API pages load scripts from another site, so they are off.
app = FastAPI(title="What Experts Skip", lifespan=lifespan, docs_url=None, redoc_url=None)
app.include_router(author.router)
app.include_router(trials.router)
app.include_router(example.router)

HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:;"
    " media-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


@app.middleware("http")
async def safe_headers(request: Request, call_next: RequestResponseEndpoint) -> Response:
    response = await call_next(request)
    for name, value in HEADERS.items():
        response.headers.setdefault(name, value)
    return response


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
    # What the register page tells people before they send something.
    max_upload_mb: int
    task_days: int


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
        max_upload_mb=settings.max_upload_mb,
        task_days=settings.task_days,
    )


# After "npm run build" one program serves the screens and the API.
if FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
