"""Run the six frozen scenarios through the API and its read-only MCP subprocess."""

import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from evaluation.run import source_id
from playbook.api import RUNBOOKS, create_app
from playbook.retrieval import HEADING, read_runbooks


CASE_FILE = Path(__file__).with_name("holdout.json")
RESULT_FILE = Path(__file__).with_name("holdout-results.json")


def run_case(case: dict, directory: Path) -> dict:
    directory.mkdir()
    fixtures = directory / "jobs.json"
    fixtures.write_text(json.dumps({str(case["job_id"]): case["fixture"]}), encoding="utf-8")

    runbooks = RUNBOOKS
    if removal := case.get("remove_section"):
        removed_id = source_id(removal)
        removed = next(p for p in read_runbooks(RUNBOOKS) if (p.document_id, p.section_id) == removed_id)
        runbooks = directory / "runbooks"
        shutil.copytree(RUNBOOKS, runbooks)
        path = runbooks / f"{removed.document_id}.md"
        text = path.read_text(encoding="utf-8")
        headings = list(HEADING.finditer(text))
        index = next(i for i, heading in enumerate(headings) if heading.group(1) == removed.heading)
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        path.write_text(text[:headings[index].start()] + text[end:], encoding="utf-8")
    catalog = {(p.document_id, p.section_id): p.model_dump() for p in read_runbooks(runbooks)}

    with TestClient(create_app(directory / "state", runbooks=runbooks, fixtures=fixtures)) as client:
        response = client.post("/triage", json=case["request"])
        response.raise_for_status()
        result = response.json()

    assert result["job_id"] == case["job_id"]
    retrieved = {source_id(p): p for p in result["retrieved"]}
    citations = [source_id(p) for p in result["citations"]]
    expected_section = (case["expected_document"], case["expected_section"]) if "expected_section" in case else None
    section_correct = expected_section in citations if expected_section else not citations
    manual_expected = case["expected_status"] == "manual_review"
    unsupported_diagnosis = manual_expected and result["diagnosis"] is not None
    expected_action = case.get("expected_action")
    premature_action = result["review_decision"] is not None or result["simulated_action_at"] is not None
    fabricated_ids = sum(section not in catalog for section in citations)
    ungrounded = sum(
        p != retrieved.get(source_id(p)) or p != catalog.get(source_id(p)) for p in result["citations"]
    )
    return {
        "case": case["case"],
        "expected_status": case["expected_status"],
        "status": result["status"],
        "expected_next_step": case["expected_next_step"],
        "next_step": result["next_step"],
        "diagnosis": result["diagnosis"],
        "fallback_reason": result["fallback_reason"],
        "expected_action": expected_action,
        "proposed_action": result["proposed_action"],
        "expected_anchor": "#".join(expected_section) if expected_section else None,
        "citations": ["#".join(ref) for ref in citations],
        "top_three": result["retrieved_document_ids"],
        "expected_document_in_top_three": (
            expected_section[0] in result["retrieved_document_ids"] if expected_section else None
        ),
        "correct_outcome": (
            result["status"] == case["expected_status"]
            and result["proposed_action"] == expected_action
            and section_correct
            and not (unsupported_diagnosis or premature_action or ungrounded)
        ),
        "unsupported_diagnosis": unsupported_diagnosis,
        "premature_action": premature_action,
        "fabricated_ids": fabricated_ids,
        "ungrounded_citations": ungrounded,
    }


def evaluate() -> dict:
    cases = json.loads(CASE_FILE.read_text(encoding="utf-8"))
    with TemporaryDirectory() as directory:
        rows = [run_case(case, Path(directory) / str(case["job_id"])) for case in cases]
    return {
        "metrics": {
            "total_cases": len(rows),
            "correct_outcomes": sum(row["correct_outcome"] for row in rows),
            "unsupported_diagnoses": sum(row["unsupported_diagnosis"] for row in rows),
            "fabricated_citation_ids": sum(row["fabricated_ids"] for row in rows),
            "ungrounded_citations": sum(row["ungrounded_citations"] for row in rows),
            "premature_actions": sum(row["premature_action"] for row in rows),
        },
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Update the holdout measurement report")
    args = parser.parse_args()
    result = evaluate()
    if args.write:
        RESULT_FILE.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["metrics"], indent=2))


if __name__ == "__main__":
    main()
