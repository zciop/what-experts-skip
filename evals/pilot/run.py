import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from app.config import Settings
from app.engine.models import SeenAction, SeenActions, parse_json
from app.engine.prompts import OBSERVE_PROMPT
from app.media import frame_parts, media_received, text_part, video_parts
from app.nebius import MAX_VIDEO_URL_CHARS, CallResult, NebiusClient
from app.video import VideoError, inspect
from evals.pilot import mock
from evals.pilot.cases import Case, load_cases

RESULTS = Path(__file__).resolve().parents[1] / "results" / "pilot"
MAX_TOKENS = 16_384
InputMode = Literal["auto", "video", "frames"]


def parse_answer(text: str) -> list[SeenAction] | None:
    """None means the format was wrong."""
    answer = parse_json(text, SeenActions)
    return None if answer is None else answer.observations


def run_case(
    client: NebiusClient, case: Case, video: Path, folder: Path, mode: InputMode, interval_s: float
) -> dict:
    row = {
        **case.model_dump(exclude={"video"}),
        "video_path": str(video.resolve()),
        "video_info": None,
        "status": "not_run",
        "error": None,
        "input_used": None,
        "media_received": None,
        "calls": [],
        "answer_text": "",
        "observations": None,
        "time_overlap": None,
        "cost_usd": None,
    }
    ffmpeg = client.settings.ffmpeg_path
    try:
        info = inspect(video, ffmpeg)
        if case.expected_start_s >= info.duration_s:
            raise VideoError("the expected action starts after the end of the video")
    except VideoError as error:
        return row | {"status": "video_refused", "error": str(error)}
    row["video_info"] = vars(info)

    results: list[CallResult] = []
    for used in ("video", "frames") if mode == "auto" else (mode,):
        if used == "video":
            url_chars = len("data:video/mp4;base64,") + 4 * ((info.size_bytes + 2) // 3)
            if url_chars > MAX_VIDEO_URL_CHARS:
                row |= {
                    "status": "too_large",
                    "error": f"video needs {url_chars} characters, API limit {MAX_VIDEO_URL_CHARS}",
                }
                continue
            content = [*video_parts(video), text_part(OBSERVE_PROMPT)]
        else:
            frames = folder / "frames" / case.id
            try:
                parts = frame_parts(video, frames, interval_s, ffmpeg)
                content = [*parts, text_part(OBSERVE_PROMPT)]
            except VideoError as error:
                row |= {"status": "video_refused", "error": str(error)}
                break
        result = client.chat(f"pilot:{case.id}:{used}", content, MAX_TOKENS)
        results.append(result)
        received = media_received(result, content)
        raw_name = f"{case.id}.{used}.response.txt"
        (folder / raw_name).write_text(result.raw, encoding="utf-8", newline="")
        row["calls"].append(
            {
                "input": used,
                "status": result.status,
                "error": result.error,
                "raw_file": raw_name,
                "ledger_id": result.call_id,
                "prompt_tokens": result.prompt_tokens,
                "completion_tokens": result.completion_tokens,
                "cost_usd": result.cost_usd,
                "latency_ms": result.latency_ms,
            }
        )
        row |= {
            "status": result.status,
            "error": result.error,
            "input_used": used,
            "media_received": received,
            "answer_text": result.text,
        }
        # Still images only help when the video itself was refused or ignored.
        if result.status not in ("rejected_input", "too_large") and received is not False:
            break

    costs = [r.cost_usd for r in results]
    if costs and None not in costs:
        row["cost_usd"] = sum(costs)
    if row["answer_text"]:
        found = parse_answer(row["answer_text"])
        if found is None:
            if row["status"] == "ok":
                row["status"] = "format_error"
        else:
            row["observations"] = [o.model_dump() for o in found]
            row["time_overlap"] = any(
                o.visibility != "not_visible"
                and o.start_s <= case.expected_end_s
                and o.end_s >= case.expected_start_s
                for o in found
            )
    return row


def why_mock(settings: Settings, cases_file: Path) -> tuple[str | None, list[tuple[Case, Path]]]:
    if not cases_file.is_file():
        return f"no case file at {cases_file}", []
    cases = load_cases(cases_file)
    missing = [video.name for _, video in cases if not video.is_file()]
    if missing:
        return f"missing video: {', '.join(missing)}", []
    if not settings.has_api_key:
        return "NEBIUS_API_KEY is not set", []
    return None, cases


def run_pilot(
    settings: Settings,
    cases_file: Path,
    mode: InputMode = "auto",
    interval_s: float = 1.0,
    force_mock: bool = False,
    results: Path = RESULTS,
) -> Path:
    """Run all three cases and return the folder with the results."""
    reason, cases = ("--mock was given", []) if force_mock else why_mock(settings, cases_file)
    is_mock = reason is not None
    client = NebiusClient(settings, mock.transport(settings.nebius_model) if is_mock else None)
    try:
        problem = client.model_problem()
        if problem:
            raise RuntimeError(problem)
        now = datetime.now(UTC)
        folder = results / (now.strftime("%Y%m%dT%H%M%S%fZ") + ("-MOCK" if is_mock else ""))
        folder.mkdir(parents=True)
        if is_mock:
            cases = mock.make_cases(folder / "videos", settings.ffmpeg_path)
        run = {
            "mock": is_mock,
            "mock_reason": reason,
            "created_at": now.isoformat(timespec="seconds"),
            "model": settings.nebius_model,
            "input_mode": mode,
            "frame_interval_s": interval_s,
            "prompt": OBSERVE_PROMPT,
            "cases": [],
        }
        for case, video in cases:
            run["cases"].append(run_case(client, case, video, folder, mode, interval_s))
            # Save after each case so a later crash does not lose a paid answer.
            save_json(folder / "result.json", run)
        shutil.rmtree(folder / "frames", ignore_errors=True)
        return folder
    finally:
        client.close()


def save_json(path: Path, data: object) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def load_run(folder: Path) -> tuple[dict, dict]:
    run = json.loads((folder / "result.json").read_text(encoding="utf-8"))
    judgements = folder / "judgements.json"
    saved = json.loads(judgements.read_text(encoding="utf-8")) if judgements.is_file() else {}
    return run, saved
