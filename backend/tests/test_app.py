import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import REPO_ROOT, Settings
from app.ffmpeg import find_ffmpeg
from app.main import app, get_settings

FAKE_KEY = "test-value-not-a-real-key"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


@pytest.fixture
def status_for():
    def request(**values):
        app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None, **values)
        return TestClient(app).get("/api/status")

    yield request
    app.dependency_overrides.clear()


def test_status_without_key(status_for, tmp_path):
    response = status_for(database_path=tmp_path / "nested" / "app.sqlite3")
    assert response.status_code == 200
    assert response.json() == {
        "database": True,
        "ffmpeg": True,
        "api_key_set": False,
        "model": "nvidia/Nemotron-3.5-Super-VL",
        "max_upload_mb": 500,
        "task_days": 0,
    }


def test_key_is_never_exposed(status_for, tmp_path):
    response = status_for(database_path=tmp_path / "app.sqlite3", nebius_api_key=FAKE_KEY)
    assert response.json()["api_key_set"] is True
    assert FAKE_KEY not in response.text
    assert FAKE_KEY not in repr(Settings(_env_file=None, nebius_api_key=FAKE_KEY))


def test_failures_are_reported(status_for, tmp_path):
    # A directory cannot be opened as a database file.
    body = status_for(database_path=tmp_path, ffmpeg_path=str(tmp_path / "missing")).json()
    assert body["database"] is False
    assert body["ffmpeg"] is False


def test_cost_limit(monkeypatch):
    assert Settings(_env_file=None).cost_limit_usd == 5
    monkeypatch.setenv("COST_LIMIT_USD", "1.5")
    assert Settings(_env_file=None).cost_limit_usd == 1.5
    for bad in ("-1", "inf", "nan"):
        monkeypatch.setenv("COST_LIMIT_USD", bad)
        with pytest.raises(ValidationError):
            Settings(_env_file=None)


def test_env_example_matches_defaults():
    from_example = Settings(_env_file=REPO_ROOT / ".env.example")
    assert from_example == Settings(_env_file=None)
    assert from_example.database_file == REPO_ROOT / Path("data/app.sqlite3")


def test_ffmpeg_can_encode_mp4(tmp_path):
    output = tmp_path / "blank.mp4"
    source = "color=c=black:s=64x64:d=0.2"
    subprocess.run(
        [find_ffmpeg(), "-v", "error", "-f", "lavfi", "-i", source, str(output)],
        check=True,
        timeout=30,
    )
    assert output.stat().st_size > 0
