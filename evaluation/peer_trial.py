"""Run a short, timed triage exercise with the original synthetic fixtures."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from fastapi.testclient import TestClient

from playbook.api import RUNBOOKS, create_app


CASES = (
    ("runbooks", 401, "Job 401 hasn't resumed after a retry."),
    ("assistant", 402, "Job 402 is still retrying. The scheduler also shows a queued interval."),
    ("assistant", 902, "Job 902 reportedly timed out. The worker summary disagrees."),
    ("runbooks", 901, "Job 901 reported a timeout, but the elapsed-time sample is missing."),
)


def conduct(client: TestClient, runbooks: dict[str, Path], fixtures: dict) -> list[dict]:
    results = []
    for method, job_id, ticket in CASES:
        input("\nPress Enter when ready for the next case. ")
        print(f"\n{method.title()} · {ticket}")
        started = perf_counter()
        fixture = fixtures[str(job_id)]
        if method == "runbooks":
            print(json.dumps(fixture, indent=2))
            print("Available runbooks: " + ", ".join(runbooks))
        else:
            response = client.post("/triage", json={"ticket": ticket})
            response.raise_for_status()
            record = response.json()
            print(json.dumps({
                "status": record["status"],
                "evidence": record["diagnosis"] or record["fallback_reason"],
                "next_step": record["next_step"],
                "proposed_action": record["proposed_action"],
                "citations": [f"{p['document_id']}#{p['section_id']}" for p in record["citations"]],
            }, indent=2))

        runbook_opens = 0
        evidence_requests = 0
        while True:
            answer = input("Disposition and next step, or :runbook ID / :evidence > ").strip()
            if answer.startswith(":runbook "):
                source = runbooks.get(answer.removeprefix(":runbook ").strip())
                if source is None:
                    print("Available runbooks: " + ", ".join(runbooks))
                else:
                    print(source.read_text(encoding="utf-8"))
                    runbook_opens += 1
            elif answer == ":evidence":
                print(json.dumps(fixture, indent=2))
                evidence_requests += 1
            elif answer and not answer.startswith(":"):
                break
        results.append({
            "method": method,
            "job_id": job_id,
            "seconds_to_answer": round(perf_counter() - started, 2),
            "runbook_opens": runbook_opens,
            "evidence_requests": evidence_requests,
            "answer": answer,
        })
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Save a JSON transcript to the specified path")
    args = parser.parse_args()
    runbooks = {path.stem: path for path in sorted(RUNBOOKS.glob("*.md"))}
    fixtures = json.loads((RUNBOOKS.parent / "jobs.json").read_text(encoding="utf-8"))
    print("State the disposition and the next diagnostic step you would take.")
    print("Use :runbook ID to open a source or :evidence to request the raw job record.")
    with TemporaryDirectory() as directory, TestClient(create_app(Path(directory))) as client:
        result = conduct(client, runbooks, fixtures)
    transcript = json.dumps(result, indent=2)
    print(transcript)
    if args.output:
        args.output.write_text(transcript + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
