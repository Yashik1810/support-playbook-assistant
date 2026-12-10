from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from time import perf_counter

from playbook.models import TriageResponse


def now() -> datetime:
    return datetime.now(timezone.utc)


class Store:
    def __init__(self, path: Path):
        self.path = path
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS triage (
                    id TEXT PRIMARY KEY,
                    body TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit_log (
                    sequence INTEGER PRIMARY KEY,
                    triage_id TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    latency_ms REAL NOT NULL,
                    details TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS audit_by_ticket ON audit_log(triage_id, sequence);
                CREATE UNIQUE INDEX IF NOT EXISTS one_simulated_action
                    ON audit_log(triage_id) WHERE stage = 'simulated_action';
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            with db:
                yield db
        finally:
            db.close()

    def audit(self, triage_id: str, stage: str, started: float, **details) -> None:
        with self.connect() as db:
            self.write_event(db, triage_id, stage, started, **details)

    @staticmethod
    def write_event(db, triage_id: str, stage: str, started: float, **details) -> None:
        db.execute(
            "INSERT INTO audit_log(triage_id, occurred_at, stage, latency_ms, details) "
            "VALUES (?, ?, ?, ?, ?)",
            (triage_id, now().isoformat(), stage, round((perf_counter() - started) * 1000, 3),
             json.dumps(details)),
        )

    @staticmethod
    def read(db, triage_id: str) -> TriageResponse | None:
        row = db.execute("SELECT body FROM triage WHERE id = ?", (triage_id,)).fetchone()
        return TriageResponse.model_validate_json(row[0]) if row else None

    @staticmethod
    def save(db, response: TriageResponse) -> None:
        db.execute(
            "INSERT INTO triage VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET body = excluded.body",
            (str(response.id), response.model_dump_json()),
        )
