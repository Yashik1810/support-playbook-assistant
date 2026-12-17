from contextlib import asynccontextmanager
from datetime import datetime
import os
from pathlib import Path
import re
import sqlite3
from time import perf_counter
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from langsmith import tracing_context

from playbook.models import Decision, ReviewRequest, Status, TriageRequest, TriageResponse
from playbook.retrieval import VectorIndex
from playbook.store import Store, now
from playbook.workflow import build_workflow


RUNBOOKS = Path(__file__).parent / "data" / "runbooks"
JOB_REFERENCE = re.compile(r"\bjob\b\s*#?\s*([0-9]+)\b", re.IGNORECASE)


def identify(body: TriageRequest) -> tuple[int | None, str | None]:
    references = {number.lstrip("0") for number in JOB_REFERENCE.findall(body.ticket)}
    if body.job_id is not None:
        references.add(str(body.job_id))
    if len(references) != 1:
        return None, "Supply a single synthetic job identifier for the ticket."
    number = references.pop()
    if not number or len(number) > 6:
        return None, "The synthetic job identifier must be between 1 and 999999."
    return int(number), None


def thread(triage_id: str) -> dict:
    return {"configurable": {"thread_id": triage_id}}


def create_app(
    state_dir: Path | None = None, *, runbooks: Path = RUNBOOKS, fixtures: Path | None = None,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        directory = state_dir if state_dir is not None else Path(os.getenv("PLAYBOOK_STATE_DIR", ".state"))
        directory.mkdir(parents=True, exist_ok=True)
        app.state.store = Store(directory / "playbook.sqlite3")
        with app.state.store.connect() as db:
            index = VectorIndex(db, runbooks)
        checkpoint_db = sqlite3.connect(
            directory / "checkpoints.sqlite3", timeout=30, check_same_thread=False,
        )
        try:
            app.state.graph = build_workflow(
                app.state.store, index, SqliteSaver(checkpoint_db), fixtures=fixtures,
            )
            yield
        finally:
            checkpoint_db.close()

    app = FastAPI(title="Support Playbook Assistant", lifespan=lifespan)

    @app.post("/triage", response_model=TriageResponse, status_code=201)
    def triage(body: TriageRequest, request: Request) -> TriageResponse:
        started = perf_counter()
        triage_id = str(uuid4())
        created = now()
        job_id, reason = identify(body)
        graph_input = {"id": triage_id, "job_id": job_id}
        if reason:
            graph_input.update(
                fallback_reason=reason,
                next_step="Verify the affected job in the scheduler and submit one numeric job ID.",
            )
        with tracing_context(enabled=False):
            state = request.app.state.graph.invoke(graph_input, thread(triage_id))
        response = TriageResponse.model_validate({**state, "created_at": created, "updated_at": now()})
        store = request.app.state.store
        with store.connect() as db:
            store.save(db, response)
            store.write_event(db, triage_id, "triage_completed", started, status=response.status)
        return response

    @app.get("/triage/{id}", response_model=TriageResponse)
    def get_triage(id: UUID, request: Request) -> TriageResponse:
        store = request.app.state.store
        with store.connect() as db:
            response = store.read(db, str(id))
        if response is None:
            raise HTTPException(404, "Triage record was not found")
        return response

    @app.post("/triage/{id}/review", response_model=TriageResponse)
    def review(id: UUID, body: ReviewRequest, request: Request) -> TriageResponse:
        started = perf_counter()
        triage_id = str(id)
        store = request.app.state.store
        graph = request.app.state.graph
        with store.connect() as db:
            # Serialize review across processes, including the separate checkpoint write.
            db.execute("BEGIN IMMEDIATE")
            response = store.read(db, triage_id)
            if response is None:
                raise HTTPException(404, "Triage record was not found")
            if response.review_decision == body.decision:
                return response
            if response.status != Status.PENDING:
                raise HTTPException(409, "This triage record cannot accept that review")
            config = thread(triage_id)
            with tracing_context(enabled=False):
                state = graph.get_state(config).values
                # A retry can finish projecting a previously committed graph decision.
                if not state.get("review_decision"):
                    state = graph.invoke(Command(resume=body.decision.value), config)
            if state.get("review_decision") != body.decision:
                raise HTTPException(409, "A different review decision was already recorded")
            timestamp = now()
            # Checkpoints written before review timestamps were persisted use the projection time.
            decision_time = state.get("reviewed_at")
            reviewed_at = datetime.fromisoformat(decision_time) if decision_time else timestamp
            approved = body.decision == Decision.APPROVE
            reviewed = response.model_copy(update={
                "status": Status(state["status"]),
                "review_decision": body.decision,
                "reviewed_at": reviewed_at,
                "updated_at": timestamp,
                "simulated_action_at": timestamp if approved else None,
            })
            store.save(db, reviewed)
            store.write_event(
                db, triage_id, "review", started, previous_status=response.status,
                status=reviewed.status, decision=body.decision, action=response.proposed_action,
                reviewed_at=reviewed_at.isoformat(),
            )
            if approved:
                store.write_event(
                    db, triage_id, "simulated_action", started, action=response.proposed_action,
                    job_id=response.job_id,
                )
        return reviewed

    return app


app = create_app()
