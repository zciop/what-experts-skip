import sqlite3
from typing import Annotated

from fastapi import Depends, FastAPI
from pydantic import BaseModel

from app.config import Settings
from app.db import connect
from app.ffmpeg import ffmpeg_works

app = FastAPI(title="What Experts Skip")


class Status(BaseModel):
    database: bool
    ffmpeg: bool
    # Only says that a key exists. It has not been tried against the API.
    api_key_set: bool
    model: str


def get_settings() -> Settings:
    return Settings()


@app.get("/api/status")
def status(settings: Annotated[Settings, Depends(get_settings)]) -> Status:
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
