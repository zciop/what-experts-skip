from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from evals.pilot.cases import CaseId
from evals.pilot.run import load_run, save_json
from evals.pilot.verdict import Judgement, decide


class JudgementInput(BaseModel):
    case_id: CaseId
    value: Judgement


def create_app(folder: Path) -> FastAPI:
    app = FastAPI(title="Pilot review")
    # Refuse other host names so a website cannot reach this page through DNS tricks.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    def state() -> dict:
        run, judgements = load_run(folder)
        return {"run": run, "judgements": judgements, "verdict": decide(run, judgements)}

    @app.get("/")
    def page() -> FileResponse:
        return FileResponse(Path(__file__).with_name("review.html"))

    @app.get("/api/run")
    def read() -> dict:
        return state()

    @app.get("/video/{case_id}")
    def video(case_id: CaseId) -> FileResponse:
        run, _ = load_run(folder)
        for case in run["cases"]:
            if case["id"] == case_id and Path(case["video_path"]).is_file():
                return FileResponse(case["video_path"], media_type="video/mp4")
        raise HTTPException(404)

    @app.post("/api/judgements")
    def judge(body: JudgementInput) -> dict:
        run, judgements = load_run(folder)
        case = next((c for c in run["cases"] if c["id"] == body.case_id), None)
        if case is None or not case["answer_text"]:
            raise HTTPException(409, "there is no answer to judge")
        save_json(folder / "judgements.json", judgements | {body.case_id: body.value})
        return state()

    return app
