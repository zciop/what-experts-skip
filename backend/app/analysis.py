"""Look for gaps in the background. Without a key the answers are made up and marked MOCK."""

import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx2

from app.config import Settings
from app.engine.independent import run_independent
from app.engine.manual import split_steps
from app.engine.models import EngineResult
from app.engine.single import run_single
from app.media import frame_parts, video_parts
from app.nebius import NebiusClient
from app.tasks import Tasks

log = logging.getLogger(__name__)
ANSWERED = ("ok", "no_candidate", "not_visible")


def mock_transport(manual: str, duration_s: float) -> httpx2.MockTransport:
    """Up to three made-up questions about real steps, so every screen can be tried."""
    steps = split_steps(manual)
    picked = sorted({0, len(steps) // 2, len(steps) - 1})
    observations, candidates, checks = [], [], []
    for number, position in enumerate(picked):
        start = duration_s * (number + 0.4) / len(picked)
        conflict = number == 2
        observations.append(
            {
                "start_s": start,
                "end_s": min(duration_s, start + 1),
                "object": f"[MOCK] part {number + 1}",
                "action": "a made-up action",
                "before": "[MOCK] loose",
                "after": "[MOCK] held",
                "visibility": "visible",
            }
        )
        candidates.append(
            {
                "step_id": steps[position].step_id,
                "observation": number,
                "object": f"[MOCK] part {number + 1}",
                "action": "a made-up action",
                "relation": "conflict" if conflict else "missing",
                "impact": "high",
                "certainty": "low",
                "question": f"[MOCK] What happens if made-up action {number + 1} is skipped?",
                "instruction": f"[MOCK] Do made-up action {number + 1}.",
            }
        )
        checks.append({"group": number, "shown": "yes"})
    text = json.dumps({"observations": observations, "candidates": candidates, "checks": checks})
    choice = {"finish_reason": "stop", "message": {"content": text}}
    return httpx2.MockTransport(
        lambda request: httpx2.Response(200, json={"mock": True, "choices": [choice]})
    )


def _look(settings: Settings, video: Path, duration_s: float, manual: str) -> EngineResult:
    mock = None if settings.has_api_key else mock_transport(manual, duration_s)
    client = NebiusClient(settings, mock)
    try:
        if settings.media_input == "video":
            media = video_parts(video)
        else:
            with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                media = frame_parts(video, Path(folder), ffmpeg=settings.ffmpeg_path)
        if settings.detection_method == "S":
            return run_single(client, media, duration_s, manual)
        return run_independent(client, video, media, duration_s, manual)
    finally:
        client.close()


def analyze(settings: Settings, task_id: str) -> None:
    """Always ends in a saved state, so the screen never waits forever."""
    tasks = Tasks(settings.database_file)
    try:
        name, duration_s, manual = tasks.video(task_id)
        result = _look(settings, settings.media_folder / name, duration_s, manual)
    except Exception as error:
        # Only the type: a message could hold a part of the request.
        log.error("analysis failed: %s", type(error).__name__)
        tasks.finish(task_id, None, "internal")
        return
    tasks.finish(task_id, result, None if result.status in ANSWERED else result.status)
