"""A record of every model call, and the spending limit that is checked before each one."""

from datetime import UTC, datetime
from pathlib import Path

from app.db import connect

SCHEMA = """
CREATE TABLE IF NOT EXISTS model_calls (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    purpose TEXT NOT NULL,
    model TEXT NOT NULL,
    mock INTEGER NOT NULL CHECK (mock IN (0, 1)),
    status TEXT NOT NULL,
    reserved_usd REAL NOT NULL,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    cost_usd REAL,
    latency_ms INTEGER,
    error TEXT
)
"""


class BudgetExceeded(RuntimeError):
    pass


class Ledger:
    def __init__(self, path: Path, limit_usd: float) -> None:
        self.path = path
        self.limit_usd = limit_usd
        with connect(path) as db:
            db.execute(SCHEMA)

    def start(self, purpose: str, model: str, mock: bool, worst_case_usd: float) -> int:
        """Reserve the highest possible cost, or refuse the call."""
        with connect(self.path) as db:
            # Take the write lock first so two programs cannot both pass the check.
            db.execute("BEGIN IMMEDIATE")
            # A call with an unknown cost keeps counting as its highest possible cost.
            (used,) = db.execute(
                "SELECT COALESCE(SUM(COALESCE(cost_usd, reserved_usd)), 0)"
                " FROM model_calls WHERE mock = 0"
            ).fetchone()
            if not mock and used + worst_case_usd > self.limit_usd:
                raise BudgetExceeded(
                    f"${used:.4f} used or reserved, this call could cost up to"
                    f" ${worst_case_usd:.4f}, and the limit is ${self.limit_usd:.2f}"
                )
            cursor = db.execute(
                "INSERT INTO model_calls (created_at, purpose, model, mock, status, reserved_usd)"
                " VALUES (?, ?, ?, ?, 'started', ?)",
                (
                    datetime.now(UTC).isoformat(timespec="milliseconds"),
                    purpose,
                    model,
                    mock,
                    0 if mock else worst_case_usd,
                ),
            )
            return cursor.lastrowid

    def finish(
        self,
        call_id: int,
        status: str,
        latency_ms: int,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        cost_usd: float | None = None,
        error: str | None = None,
    ) -> None:
        with connect(self.path) as db:
            db.execute(
                "UPDATE model_calls SET status = ?, latency_ms = ?, prompt_tokens = ?,"
                " completion_tokens = ?, cost_usd = ?, error = ? WHERE id = ?",
                (status, latency_ms, prompt_tokens, completion_tokens, cost_usd, error, call_id),
            )
