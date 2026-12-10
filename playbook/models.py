from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


JobId = Annotated[int, Field(strict=True, ge=1, le=999_999)]


class Decision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"


class Status(StrEnum):
    DIAGNOSED = "diagnosed"
    MANUAL = "manual_review"
    PENDING = "awaiting_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class Action(StrEnum):
    RESTART = "restart"
    CONFIGURE = "configuration_change"


class TriageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ticket: Annotated[str, Field(min_length=1, max_length=2000)]
    job_id: JobId | None = None

    @model_validator(mode="after")
    def validate_ticket(self):
        if not self.ticket.strip():
            raise ValueError("Ticket must contain a description")
        return self


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Decision


class Passage(BaseModel):
    document_id: str
    section_id: str
    heading: str
    passage: str


class TriageResponse(BaseModel):
    id: UUID
    job_id: JobId | None
    status: Status
    diagnosis: str | None = None
    next_step: str | None = None
    fallback_reason: str | None = None
    proposed_action: Action | None = None
    citations: list[Passage] = Field(default_factory=list)
    retrieved: list[Passage] = Field(default_factory=list)
    retrieved_document_ids: list[str] = Field(default_factory=list)
    review_decision: Decision | None = None
    simulated_action_at: datetime | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class JobStatus(BaseModel):
    state: str
    signal: str | None = None
    attempt_count: Annotated[int, Field(ge=0)]
    timeout_seconds: int | None = None
    memory_limit_mb: int | None = None
    queue_age_seconds: int | None = None
    retry_age_seconds: int | None = None
    upstream_ready: bool | None = None
    schema_mismatches: int | None = None
    lock_age_seconds: int | None = None
    rejected_rows: int | None = None


class Attempt(BaseModel):
    number: Annotated[int, Field(ge=1)]
    outcome: str
    signal: str | None = None
    elapsed_seconds: int | None = None
    peak_memory_mb: int | None = None
