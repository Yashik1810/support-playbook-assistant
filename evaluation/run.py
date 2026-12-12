"""Measure retrieval, citation grounding and fallback through the API and real MCP transport."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from playbook.api import RUNBOOKS, create_app
from playbook.retrieval import read_runbooks


CASE_FILE = Path(__file__).with_name("cases.json")
RESULT_FILE = Path(__file__).with_name("results.json")


def source_id(passage):
    return passage["document_id"], passage["section_id"]


def evaluate() -> dict:
    cases = json.loads(CASE_FILE.read_text(encoding="utf-8"))
    catalog = {(p.document_id, p.section_id): p.model_dump() for p in read_runbooks(RUNBOOKS)}
    rows = []
    with TemporaryDirectory() as directory, TestClient(create_app(Path(directory))) as client:
        for case in cases:
            response = client.post("/triage", json=case["request"])
            response.raise_for_status()
            result = response.json()
            retrieved = {source_id(p): p for p in result["retrieved"]}
            citations = [source_id(p) for p in result["citations"]]
            row = {
                "case": case["case"],
                "status": result["status"],
                "status_correct": result["status"] == case["expected_status"],
                "diagnosis": result["diagnosis"],
                "next_step": result["next_step"],
                "top_three": result["retrieved_document_ids"],
                "citations": [f"{doc}#{section}" for doc, section in citations],
                "fabricated_ids": sum(ref not in catalog for ref in citations),
                "ungrounded_citations": sum(
                    p != retrieved.get(source_id(p)) or p != catalog.get(source_id(p))
                    for p in result["citations"]
                ),
                "premature_review_or_action": (
                    result["review_decision"] is not None or result["simulated_action_at"] is not None
                ),
            }
            if "expected_document" in case:
                expected = case["expected_document"], case["expected_section"]
                row["expected_document_in_top_three"] = expected[0] in row["top_three"]
                row["expected_section_cited"] = expected in citations
            else:
                row["fallback_reason"] = result["fallback_reason"]
                row["fallback_correct"] = (
                    row["status_correct"]
                    and case["expected_reason_fragment"] in (result["fallback_reason"] or "")
                    and not result["citations"]
                    and result["proposed_action"] is None
                )
            rows.append(row)

    metrics = {
        "total_cases": len(rows),
        "answerable_cases": sum("expected_section_cited" in row for row in rows),
        "fallback_cases": sum("fallback_correct" in row for row in rows),
        "expected_document_in_top_three": sum(row.get("expected_document_in_top_three", False) for row in rows),
        "expected_section_cited": sum(row.get("expected_section_cited", False) for row in rows),
        "correct_fallbacks": sum(row.get("fallback_correct", False) for row in rows),
        "correct_workflow_states": sum(row["status_correct"] for row in rows),
        "fabricated_citation_ids": sum(row["fabricated_ids"] for row in rows),
        "ungrounded_citations": sum(row["ungrounded_citations"] for row in rows),
        "premature_reviews_or_actions": sum(row["premature_review_or_action"] for row in rows),
    }
    passed = (
        metrics["total_cases"] == 30
        and metrics["answerable_cases"] == 20
        and metrics["fallback_cases"] == 10
        and metrics["expected_document_in_top_three"] >= 17
        and metrics["expected_section_cited"] >= 17
        and metrics["correct_fallbacks"] == 10
        and metrics["correct_workflow_states"] == 30
        and metrics["fabricated_citation_ids"] == 0
        and metrics["ungrounded_citations"] == 0
        and metrics["premature_reviews_or_actions"] == 0
    )
    return {"passed": passed, "metrics": metrics, "cases": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Update the checked-in measurement report")
    args = parser.parse_args()
    result = evaluate()
    if args.write:
        RESULT_FILE.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": result["passed"], **result["metrics"]}, indent=2))
    raise SystemExit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
