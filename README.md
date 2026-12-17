# Support Playbook Assistant

A local Python API for triaging synthetic ETL incidents. It looks up job metadata through read-only MCP tools, retrieves Markdown runbook passages, and recommends the next diagnostic step with citations. Proposed restarts and configuration changes pause for an explicit review. Approval records a simulated action in SQLite.

## Setup

Requires Python 3.12 or newer (below 3.15) and uv. From this directory:

```sh
uv sync --locked
uv run --locked uvicorn playbook.api:app --host 127.0.0.1 --port 8000
```

Open the generated API documentation at <http://127.0.0.1:8000/docs>. The API starts the MCP subprocess on demand using stdio. It uses no credentials, hosted models, or separate infrastructure.

```sh
curl -sS http://127.0.0.1:8000/triage \
  -H 'Content-Type: application/json' \
  -d '{"ticket":"Job 142 timed out after its third attempt."}'
```

| Endpoint | Input | Result |
| --- | --- | --- |
| `POST /triage` | `{"ticket":"Job 142 timed out"}` with optional integer `job_id` | `201` with a triage UUID, workflow status, observed evidence, next step, and citations when supported |
| `GET /triage/{id}` | Triage UUID from the creation response | `200` with the persisted record, or `404` |
| `POST /triage/{id}/review` | `{"decision":"approve"}` or `{"decision":"reject"}` | `200` with the final record, `404` for an unknown record, or `409` for an unavailable or conflicting review |

Pass a numeric job reference in the ticket (for example, `Job #142`) or send the `job_id` field. If both are present, they must agree. A diagnosis may finish as `diagnosed`, `manual_review`, or `awaiting_review`. A diagnosis cites the supporting passage and states evidence from the job record, such as the attempt runtime and its configured timeout. Tickets in `manual_review` explain the gap and name what the on-call engineer should check next. Repeating the same review returns the original decision and timestamps. A different decision receives `409`.

## Demo and tests

```sh
uv run --locked python -m evaluation.demo
uv run --locked pytest -q
uv run --locked python -m evaluation.run
uv run --locked python -m evaluation.run_holdout
uv run --locked python -m evaluation.compare_retrieval
```

The runnable demo uses a disposable database and exercises the endpoints through FastAPI's test client with the real MCP subprocess. It shows a timeout diagnosis, an approved restart, a repeated approval, and a rejected configuration change. See the [recorded output](evaluation/demo.txt).

## Benchmark

The [30 cases](evaluation/cases.json) use the checked-in [synthetic jobs](playbook/data/jobs.json) and cover all eight runbooks. They include missing evidence, conflicting signals, unavailable MCP tools, and instructions embedded in ticket text. The runner exercises the API with fresh SQLite state and checks citations against both the retrieved passages and the Markdown corpus.

| Measure | Acceptance threshold | Measured |
| --- | ---: | ---: |
| Expected runbook in the top three | 17 of 20 | 20 of 20 |
| Expected section cited | 17 of 20 | 20 of 20 |
| Correct manual fallbacks | 10 of 10 | 10 of 10 |
| Fabricated citation IDs | 0 across 30 | 0 across 30 |

The [measurement report](evaluation/results.json) includes case-level outcomes. Run `uv run --locked python -m evaluation.run --write` to regenerate it. These are regression results for the synthetic corpus and its rule vocabulary.

## Retrieval comparison

The comparison uses the same MCP fixture fields and search query for all three methods. It measures ranking on the 20 answerable development cases. The end-to-end benchmark above separately verifies which sections the API actually cites.

| Search method | Expected runbook first | Expected runbook in top three | Expected section first | Expected section retrieved |
| --- | ---: | ---: | ---: | ---: |
| Keyword overlap | 16/20 | 20/20 | 16/20 | 20/20 |
| Single-word TF-IDF | 19/20 | 20/20 | 16/20 | 20/20 |
| TF-IDF with two-word features | 19/20 | 20/20 | 19/20 | 20/20 |

The two-word features moved the expected queue backlog section to first in three cases. On the mixed timeout and memory case, the expected timeout runbook still ranks second and the API cites its supporting section. Run `uv run --locked python -m evaluation.compare_retrieval --write` to reproduce the [case-level comparison](evaluation/retrieval-comparison.json).

## Day 3 triage pilot

Run `uv run --locked python -m evaluation.peer_trial` to repeat the four-case exercise. The runbook-only cases start with the raw synthetic job record and a list of runbooks. The assistant cases start with the API recommendation and can request the raw record or open a cited runbook. For each case, record a disposition and one defensible next step.

| Mode | Correct disposition and next step | Runbook opens | Additional raw-record requests | Elapsed seconds |
| --- | ---: | ---: | ---: | --- |
| Runbooks only | 2/2 | 2 | 0 | 3.21, 2.77 |
| Assistant | 2/2 | 1 | 0 | 10.54, 3.50 |

Codex performed and scored this pilot with prior knowledge of the implementation. The timings include terminal interaction and model/tool overhead and cannot establish an engineer time saving. The [trial transcript](evaluation/peer-trial-results.json) captures the four responses. In the pilot, the stale-retry recommendation prompted a lookup of the approval prerequisite. The current recommendation asks the reviewer to check the previous worker heartbeat and confirm that the worker is inactive before approving a simulated restart.

## Six-case holdout

The [six scenarios](evaluation/holdout.json) were specified before Day 2 retrieval tuning. Codex authored them with knowledge of the implementation. The runner starts the real API and MCP subprocess with isolated fixtures and, in one case, removes the expected heading from a temporary runbook copy.

| Run | Correct outcomes | Unsupported diagnoses | Fabricated citation IDs |
| --- | ---: | ---: | ---: |
| First pass | 5/6 | 1 | 0 |
| After the fix | 6/6 | 0 | 0 |

The first pass diagnosed a timeout on an attempt that had also reached its worker memory limit and carried no attempt-level cause code. The workflow now hands off that combination and asks the engineer to compare the scheduler deadline and worker eviction timestamps. The second pass is a regression check of that fix on the same scenarios.

An outcome is correct when the disposition, proposed action, and expected citation agree with the case. The [holdout report](evaluation/holdout-results.json) includes the observed and expected next steps for review. Run `uv run --locked python -m evaluation.run_holdout --write` to reproduce the final measurements. The [author brief](evaluation/holdout-brief.md) describes how to commission a fresh set.

## Résumé entry

Built a Python ETL incident-triage service with FastAPI, LangGraph, read-only MCP tools, cited runbooks, and human approval for simulated actions. On a 30-case synthetic benchmark, retrieved the expected runbook in the top three and cited the expected section for all 20 answerable cases, correctly routed all 10 fallback cases, and produced zero fabricated citations.

## Workflow and storage

- LangGraph runs lookup, retrieval, and response generation. A transient lookup error gets one retry. Job status, attempt history, and diagnostic measurements determine whether evidence supports a diagnosis.
- The local index chunks Markdown by level-two heading, embeds each section as a sparse hashed TF-IDF vector in SQLite using individual words and adjacent pairs, and ranks documents by their highest-scoring section using cosine similarity. Search terms come from the failure signal and available measurement names in the MCP response. The response cites an expected supporting section only if the vector search returned it.
- Response generation uses deterministic diagnostic rules and templates. Ticket text is used to find a job identifier. Retrieved runbook text is returned as evidence, and the workflow routes on typed metadata and code-defined review rules.
- The API saves graph checkpoints to `.state/checkpoints.sqlite3` and triage records, the vector index, and audit events to `.state/playbook.sqlite3`. Set `PLAYBOOK_STATE_DIR` to change the location. The audit records stage latency, MCP outcome and attempt, retrieved IDs, and review transitions. It stores synthetic identifiers and fixed event fields. Response events identify the sections actually cited. A review event records the action, decision, checkpointed decision time, and status transition. Review updates and approved action events commit in the same database transaction. If that transaction fails, resubmitting the same decision after a restart preserves the original decision time and records the action once.

```sh
sqlite3 .state/playbook.sqlite3 \
  'SELECT occurred_at, stage, latency_ms, details FROM audit_log ORDER BY sequence;'
```

The SDK and graph use [MCP Python SDK v1](https://github.com/modelcontextprotocol/python-sdk/tree/v1.27.0) and [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts).
