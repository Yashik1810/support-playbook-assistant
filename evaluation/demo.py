"""Demo the HTTP endpoints and inspect the resulting audit events."""

from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from playbook.api import create_app


def main():
    with TemporaryDirectory() as directory:
        state_dir = Path(directory)
        with TestClient(create_app(state_dir)) as client:
            def submit(ticket: str) -> dict:
                response = client.post("/triage", json={"ticket": ticket})
                response.raise_for_status()
                result = response.json()
                print(f"POST /triage [{response.status_code}] {ticket}")
                print(f"  Status: {result['status']}")
                print(f"  Diagnosis: {result['diagnosis']}")
                print(f"  Next step: {result['next_step']}")
                for citation in result["citations"]:
                    print(f"  Citation: {citation['document_id']}#{citation['section_id']}")
                return result

            def action_count(triage_id: str) -> int:
                with sqlite3.connect(state_dir / "playbook.sqlite3") as db:
                    row = db.execute(
                        "SELECT count(*) FROM audit_log WHERE triage_id = ? AND stage = ?",
                        (triage_id, "simulated_action"),
                    ).fetchone()
                return row[0]

            def review(record: dict, decision: str) -> dict:
                response = client.post(f"/triage/{record['id']}/review", json={"decision": decision})
                response.raise_for_status()
                result = response.json()
                print(f"POST /triage/{{id}}/review [{response.status_code}] {decision}")
                print(f"  Status: {result['status']}")
                print(f"  Simulated actions in audit: {action_count(record['id'])}")
                return result

            submit("Job 142 timed out after its third attempt.")
            print()
            pending = submit("Job 401 has an expired retry lease.")
            print(f"  Proposed action: {pending['proposed_action']}")
            print(f"  Simulated actions in audit: {action_count(pending['id'])}")
            approved = review(pending, "approve")
            duplicate = review(pending, "approve")
            assert approved == duplicate and action_count(pending["id"]) == 1
            print()
            pending = submit("Job 202 died while processing partitions.")
            rejected = review(pending, "reject")
            assert rejected["status"] == "rejected" and action_count(pending["id"]) == 0


if __name__ == "__main__":
    main()
