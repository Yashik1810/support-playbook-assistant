from functools import partial
from pathlib import Path
from time import perf_counter
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from playbook.diagnostics import Handoff, RULES, assess
from playbook.mcp_client import LookupFailure, lookup
from playbook.models import Decision, Status
from playbook.retrieval import VectorIndex, evidence_query
from playbook.store import Store, now


LOOKUP_HANDOFFS = {
    "temporarily_unavailable": Handoff(
        "The MCP lookup remained unavailable after one retry.",
        "Retrieve the job status and recent attempt summaries from the scheduler directly.",
    ),
    "not_found": Handoff(
        "No synthetic job record exists for this identifier.",
        "Verify the job ID in the scheduler or the original incident record.",
    ),
    "invalid_response": Handoff(
        "The MCP tools returned an invalid response.",
        "Retrieve the job status and attempt history from the scheduler and verify the metadata format.",
    ),
}


class State(TypedDict, total=False):
    id: str
    job_id: int | None
    signal: str
    search_query: str
    status: str
    fallback_reason: str
    retrieved: list[dict]
    retrieved_document_ids: list[str]
    citations: list[dict]
    candidate_diagnosis: str
    diagnosis: str
    next_step: str
    proposed_action: str
    review_decision: str
    reviewed_at: str


def build_workflow(store: Store, index: VectorIndex, checkpointer, *, fixtures: Path | None = None):
    def lookup_incident(state: State) -> dict:
        started = perf_counter()
        if state.get("fallback_reason"):
            store.audit(state["id"], "lookup", started, outcome="invalid_identifier")
            return {}

        for attempt in (1, 2):
            audit = partial(store.audit, state["id"], "mcp_tool", attempt=attempt)
            try:
                metadata, attempts = lookup(state["job_id"], audit, fixtures=fixtures)
            except LookupFailure as error:
                outcome = error.outcome
                if outcome == "temporarily_unavailable" and attempt == 1:
                    continue
                assessment = LOOKUP_HANDOFFS[outcome]
            else:
                assessment = assess(metadata, attempts)
                outcome = "insufficient_evidence" if isinstance(assessment, Handoff) else "ok"
            break
        store.audit(state["id"], "lookup", started, outcome=outcome, attempts=attempt)
        if isinstance(assessment, Handoff):
            return {"fallback_reason": assessment.reason, "next_step": assessment.next_step}
        return {
            "signal": assessment.signal,
            "candidate_diagnosis": assessment.diagnosis,
            "search_query": evidence_query(metadata, attempts),
        }

    def retrieve(state: State) -> dict:
        started = perf_counter()
        with store.connect() as db:
            passages, documents = index.search(db, state["search_query"])
        store.audit(
            state["id"], "retrieval", started, document_ids=documents,
            section_ids=[f"{p.document_id}#{p.section_id}" for p in passages],
        )
        return {
            "retrieved": [passage.model_dump() for passage in passages],
            "retrieved_document_ids": documents,
        }

    def generate(state: State) -> dict:
        started = perf_counter()
        rule = RULES[state["signal"]]
        citations = [p for p in state["retrieved"]
                     if (p["document_id"], p["section_id"]) == (rule.document, rule.section)]
        store.audit(
            state["id"], "response", started, outcome="cited" if citations else "missing_passage",
            citation_ids=[f"{p['document_id']}#{p['section_id']}" for p in citations],
        )
        if not citations:
            return {
                "fallback_reason": "The supporting runbook passage was absent from retrieval.",
                "next_step": f"Ask the runbook owner for the current guidance in the {rule.document} runbook.",
            }
        response = {
            "status": Status.PENDING.value if rule.action else Status.DIAGNOSED.value,
            "diagnosis": state["candidate_diagnosis"],
            "next_step": rule.next_step,
            "citations": citations,
        }
        if rule.action:
            response["proposed_action"] = rule.action.value
            store.audit(
                state["id"], "approval_requested", started,
                status=Status.PENDING, action=rule.action,
            )
        return response

    def fallback(state: State) -> dict:
        started = perf_counter()
        store.audit(state["id"], "fallback", started, status=Status.MANUAL)
        return {"status": Status.MANUAL.value}

    def approval(state: State) -> dict:
        decision = Decision(interrupt({"proposed_action": state["proposed_action"]}))
        return {
            "review_decision": decision.value,
            "reviewed_at": now().isoformat(),
            "status": Status.APPROVED.value if decision == Decision.APPROVE else Status.REJECTED.value,
        }

    graph = StateGraph(State)
    graph.add_node("lookup", lookup_incident)
    graph.add_node("retrieve", retrieve)
    graph.add_node("generate", generate)
    graph.add_node("fallback", fallback)
    graph.add_node("approval", approval)
    graph.add_edge(START, "lookup")
    graph.add_conditional_edges(
        "lookup", lambda state: "fallback" if state.get("fallback_reason") else "retrieve",
        {"fallback": "fallback", "retrieve": "retrieve"},
    )
    graph.add_edge("retrieve", "generate")

    def after_generation(state: State) -> str:
        if state.get("fallback_reason"):
            return "fallback"
        return "approval" if state.get("proposed_action") else END

    graph.add_conditional_edges(
        "generate", after_generation, {"fallback": "fallback", "approval": "approval", END: END},
    )
    graph.add_edge("fallback", END)
    graph.add_edge("approval", END)
    return graph.compile(checkpointer=checkpointer)
