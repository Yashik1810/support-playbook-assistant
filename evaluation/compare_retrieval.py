"""Compare retrieval ranking and supporting-section coverage on the development benchmark."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from evaluation.run import CASE_FILE
from playbook.api import RUNBOOKS, identify
from playbook.models import Attempt, JobStatus, Passage, TriageRequest
from playbook.retrieval import VectorIndex, evidence_query, read_runbooks, terms


FIXTURES = RUNBOOKS.parent / "jobs.json"
RESULT_FILE = Path(__file__).with_name("retrieval-comparison.json")


def keyword_search(passages: list[Passage], query: str) -> tuple[list[Passage], list[str]]:
    query_terms = set(terms(query))
    scored = [
        (len(query_terms.intersection(terms(f"{p.heading} {p.passage}"))), p)
        for p in passages
    ]
    scored.sort(key=lambda item: (-item[0], item[1].document_id, item[1].section_id))
    ranked = [p for score, p in scored if score > 0]
    documents = list(dict.fromkeys(p.document_id for p in ranked))[:3]
    return [p for p in ranked if p.document_id in documents], documents


def score(
    passages: list[Passage], documents: list[str], expected: tuple[str, str],
) -> dict:
    sections = [(p.document_id, p.section_id) for p in passages]
    return {
        "top_three": documents,
        "top_section": "#".join(sections[0]) if sections else None,
        "expected_document_rank": documents.index(expected[0]) + 1 if expected[0] in documents else None,
        "expected_section_available": expected in sections,
    }


def compare() -> dict:
    cases = json.loads(CASE_FILE.read_text(encoding="utf-8"))
    fixtures = json.loads(FIXTURES.read_text(encoding="utf-8"))
    passages = read_runbooks(RUNBOOKS)
    rows = []
    with (
        closing(sqlite3.connect(":memory:")) as db,
        closing(sqlite3.connect(":memory:")) as unigram_db,
    ):
        index = VectorIndex(db, RUNBOOKS)
        unigram_index = VectorIndex(unigram_db, RUNBOOKS, tokenize=terms)
        for case in cases:
            if "expected_document" not in case:
                continue
            job_id, reason = identify(TriageRequest.model_validate(case["request"]))
            if reason:
                raise ValueError(f"Answerable case needs a job ID: {case['case']}")
            fixture = fixtures[str(job_id)]
            query = evidence_query(
                JobStatus.model_validate(fixture["status"]),
                [Attempt.model_validate(attempt) for attempt in fixture["attempts"]],
            )
            expected = case["expected_document"], case["expected_section"]
            rows.append({
                "case": case["case"],
                "expected_section": "#".join(expected),
                "keyword": score(*keyword_search(passages, query), expected),
                "unigram_vector": score(*unigram_index.search(unigram_db, query), expected),
                "bigram_vector": score(*index.search(db, query), expected),
            })

    metrics = {}
    for strategy in ("keyword", "unigram_vector", "bigram_vector"):
        results = [row[strategy] for row in rows]
        metrics[strategy] = {
            "expected_document_first": sum(result["expected_document_rank"] == 1 for result in results),
            "expected_document_in_top_three": sum(result["expected_document_rank"] is not None for result in results),
            "expected_section_first": sum(
                row[strategy]["top_section"] == row["expected_section"] for row in rows
            ),
            "expected_section_available": sum(result["expected_section_available"] for result in results),
        }
    return {"answerable_cases": len(rows), "metrics": metrics, "cases": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Update the checked-in comparison")
    args = parser.parse_args()
    report = compare()
    if args.write:
        RESULT_FILE.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["metrics"], indent=2))


if __name__ == "__main__":
    main()
