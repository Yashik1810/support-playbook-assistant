from dataclasses import dataclass
from operator import eq, ge, gt
from typing import Callable

from playbook.models import Action, Attempt, JobStatus


@dataclass(frozen=True)
class Rule:
    document: str
    section: str
    query: str
    state: str
    measurement: str
    condition: Callable
    threshold: int | bool | str
    diagnosis: str
    next_step: str
    action: Action | None = None


RULES = {
    "deadline": Rule(
        "timeouts", "execution-deadline-exceeded",
        "execution deadline exceeded timeout elapsed seconds stage timings", "failed",
        "elapsed_seconds", ge, "timeout_seconds",
        "The latest attempt reached the job's execution timeout.",
        "Compare stage timings in the latest attempt to find which stage consumed the timeout budget.",
    ),
    "memory": Rule(
        "memory-failures", "worker-memory-limit",
        "worker memory limit out of memory peak usage partition skew", "failed",
        "peak_memory_mb", ge, "memory_limit_mb",
        "Peak worker memory reached the configured memory limit.",
        "Compare memory usage across partitions before reviewing a simulated worker memory increase.",
        Action.CONFIGURE,
    ),
    "queue": Rule(
        "queue-lag", "worker-capacity-backlog",
        "worker capacity backlog queue lag scheduler queued worker slots", "queued",
        "queue_age_seconds", ge, 300,
        "The job has been queued for at least five minutes.",
        "Check scheduler queue depth and available worker slots for this job's pool.",
    ),
    "stale_retry": Rule(
        "stale-retries", "expired-retry-lease",
        "expired retry lease stale retry heartbeat scheduler retry age", "retrying",
        "retry_age_seconds", ge, 900,
        "The retry lease has been stale for at least fifteen minutes.",
        "Check the previous worker heartbeat and review a simulated restart of the stale attempt.",
        Action.RESTART,
    ),
    "upstream": Rule(
        "upstream-delay", "missing-upstream-partition",
        "missing upstream partition dependency producer watermark availability", "blocked",
        "upstream_ready", eq, False,
        "The required upstream partition is unavailable.",
        "Check the producer watermark for the expected partition.",
    ),
    "schema": Rule(
        "schema-drift", "incompatible-source-schema",
        "incompatible source schema drift changed column types contract diff", "failed",
        "schema_mismatches", gt, 0,
        "The source schema differs from the pipeline contract.",
        "Compare the incoming column names and types with the last accepted schema.",
    ),
    "sink_lock": Rule(
        "sink-locks", "destination-lock-contention",
        "destination lock contention blocked transaction lock holder age", "failed",
        "lock_age_seconds", ge, 120,
        "A destination lock has been held for at least two minutes.",
        "Identify the destination lock holder and inspect its transaction age.",
    ),
    "bad_rows": Rule(
        "data-quality", "rejected-input-rows",
        "rejected input rows data quality validation failure quarantine sample", "failed",
        "rejected_rows", gt, 0,
        "The pipeline rejected input rows during validation.",
        "Inspect a quarantined sample and identify the first failed validation rule.",
    ),
}


def assess(status: JobStatus, attempts: list[Attempt]) -> tuple[str | None, str | None]:
    numbers = [attempt.number for attempt in attempts]
    if sorted(numbers) != list(range(1, status.attempt_count + 1)):
        return None, "The attempt history is missing entries or conflicts with the reported count."

    latest = max(attempts, key=lambda attempt: attempt.number, default=None)
    if latest and status.signal and latest.signal and status.signal != latest.signal:
        return None, "The job status and latest attempt report different failure signals."

    signal = status.signal or (latest.signal if latest else None)
    rule = RULES.get(signal)
    if rule is None:
        return None, "The job metadata is missing a failure signal covered by the runbooks."
    if status.state != rule.state:
        return None, "The job state conflicts with the failure signal."
    if rule.state == "failed" and (latest is None or latest.outcome != "failed"):
        return None, "A failed latest attempt is required to confirm this failure signal."

    measurement = getattr(status, rule.measurement, None)
    if measurement is None and latest is not None:
        measurement = getattr(latest, rule.measurement, None)
    threshold = getattr(status, rule.threshold) if isinstance(rule.threshold, str) else rule.threshold
    if measurement is None or threshold is None:
        return None, f"Required diagnostic metadata is missing ({rule.measurement})."
    if not rule.condition(measurement, threshold):
        return None, f"The recorded measurement conflicts with the failure signal ({rule.measurement})."
    return signal, None
