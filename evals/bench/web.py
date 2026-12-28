"""Two local pages: one to confirm the answers, one to judge the questions without the method."""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from evals.bench.data import Annotation, Bench
from evals.bench.run import BenchRun
from evals.bench.score import Judgement

WEB = Path(__file__).with_name("web")


def _app(page: str, title: str) -> FastAPI:
    app = FastAPI(title=title)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.mount("/web", StaticFiles(directory=WEB), name="web")
    app.add_api_route("/", lambda: FileResponse(WEB / page), include_in_schema=False)
    return app


def _clip(bench: Bench, case_id: str) -> FileResponse:
    item = next((i for i in bench.manifest().items if i.case_id == case_id), None)
    if item is None or not bench.clip(item).is_file():
        raise HTTPException(404, "no clip")
    return FileResponse(bench.clip(item), media_type="video/mp4")


def annotate_app(bench: Bench) -> FastAPI:
    app = _app("annotate.html", "Confirm answers")

    @app.get("/api/cases")
    def cases() -> list[dict]:
        notes = bench.annotations()
        rows = []
        for item in bench.manifest().items:
            note = notes.get(item.case_id) or Annotation(case_id=item.case_id, steps=[])
            rows.append(
                {
                    "item": item.model_dump() | {"length_s": item.length_s},
                    "annotation": note.model_dump(),
                    "manual": note.manual(),
                    "problems": note.problems(item),
                    "has_clip": bench.clip(item).is_file(),
                }
            )
        return rows

    @app.get("/video/{case_id}")
    def video(case_id: str) -> FileResponse:
        return _clip(bench, case_id)

    @app.put("/api/annotations/{case_id}")
    def save(case_id: str, note: Annotation) -> list[dict]:
        item = next((i for i in bench.manifest().items if i.case_id == case_id), None)
        if item is None or note.case_id != case_id:
            raise HTTPException(404, "no such case")
        if note.confirmed and note.problems(item):
            raise HTTPException(409, "; ".join(note.problems(item)))
        bench.save_annotations(bench.annotations() | {case_id: note})
        return cases()

    return app


class JudgeInput(BaseModel):
    hit: bool | None = None
    needless: int = Field(default=0, ge=0, le=20)
    grounded: bool | None = None


def judge_app(bench: Bench, folder: Path) -> FastAPI:
    app = _app("judge.html", "Judge questions")

    def state() -> dict:
        """First every question without its time, then the times of the hits.

        The text-only method has no times, so showing them earlier would give it away.
        """
        run = BenchRun(folder)
        questions = run.questions()

        def hit_or_clear(q: dict) -> bool:
            j = run.judgements.get(q["item_id"])
            is_deleted = run.data["cases"][q["case_id"]]["kind"] == "deleted"
            return j is not None and (j.hit is not None or not is_deleted)

        waiting = [q for q in questions if not hit_or_clear(q)]
        phase = "action"
        total = len(questions)
        if not waiting:
            phase = "time"
            timed = [q for q in questions if q["time"] and run.judgements[q["item_id"]].hit]
            waiting = [q for q in timed if run.judgements[q["item_id"]].grounded is None]
            total = len(timed)
        current = None
        if waiting:
            q = waiting[0]
            case = run.data["cases"][q["case_id"]]
            current = {k: v for k, v in q.items() if k != "time" or phase == "time"}
            shown = ("kind", "steps", "deleted", "answer_action", "allowed")
            current |= {k: case[k] for k in shown}
            if phase == "time":
                current["answer_time"] = [case["answer_start_s"], case["answer_end_s"]]
        return {
            "mock": run.data["mock"],
            "phase": phase if waiting else "done",
            "left": len(waiting),
            "total": total,
            "current": current,
        }

    @app.get("/api/next")
    def read() -> dict:
        return state()

    @app.get("/video/{case_id}")
    def video(case_id: str) -> FileResponse:
        return _clip(bench, case_id)

    @app.post("/api/judgements/{item_id}")
    def judge(item_id: str, body: JudgeInput) -> dict:
        current = state()
        if not current["current"] or current["current"]["item_id"] != item_id:
            raise HTTPException(409, "this is not the open question")
        run = BenchRun(folder)
        if current["phase"] == "time":
            if body.grounded is None:
                raise HTTPException(422, "grounded is required")
            run.judge(
                item_id, run.judgements[item_id].model_copy(update={"grounded": body.grounded})
            )
            return state()
        if current["current"]["kind"] == "deleted" and body.hit is None:
            raise HTTPException(422, "hit is required")
        hit = body.hit if current["current"]["kind"] == "deleted" else None
        run.judge(item_id, Judgement(hit=hit, needless=body.needless))
        return state()

    return app
