from dataclasses import dataclass
from operator import eq, ge, gt
from typing import Callable

from playbook.models import Action, Attempt, JobStatus


@dataclass(frozen=True)
class Rule:
    document: str
    section: str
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
        "failed",
        "elapsed_seconds", ge, "timeout_seconds",
        "Attempt {attempt} ran for {measurement} seconds against a {threshold}-second execution timeout.",
        "Compare stage timings in the latest attempt to find which stage consumed the timeout budget.",
    ),
    "memory": Rule(
        "memory-failures", "worker-memory-limit",
        "failed",
        "peak_memory_mb", ge, "memory_limit_mb",
        "Attempt {attempt} reached {measurement} MB of peak worker memory against a configured limit of {threshold} MB.",
        "Compare memory usage across partitions before reviewing a simulated worker memory increase.",
        Action.CONFIGURE,
    ),
    "queue": Rule(
        "queue-lag", "worker-capacity-backlog",
        "queued",
        "queue_age_seconds", ge, 300,
        "The job has been queued for {measurement} seconds. The queue-lag threshold is {threshold} seconds.",
        "Check scheduler queue depth and available worker slots for this job's pool.",
    ),
    "stale_retry": Rule(
        "stale-retries", "expired-retry-lease",
        "retrying",
        "retry_age_seconds", ge, 900,
        "The retry lease is {measurement} seconds old. The stale-lease threshold is {threshold} seconds.",
        "Check the previous worker heartbeat and confirm the worker is inactive before approving a simulated restart.",
        Action.RESTART,
    ),
    "upstream": Rule(
        "upstream-delay", "missing-upstream-partition",
        "blocked",
        "upstream_ready", eq, False,
        "The blocked job's dependency status reports that the required upstream partition is unavailable.",
        "Check the producer watermark for the expected partition.",
    ),
    "schema": Rule(
        "schema-drift", "incompatible-source-schema",
        "failed",
        "schema_mismatches", gt, 0,
        "The failed job reported a schema mismatch count of {measurement} against the pipeline contract.",
        "Compare the incoming column names and types with the last accepted schema.",
    ),
    "sink_lock": Rule(
        "sink-locks", "destination-lock-contention",
        "failed",
        "lock_age_seconds", ge, 120,
        "The destination lock has been held for {measurement} seconds. The contention threshold is {threshold} seconds.",
        "Identify the destination lock holder and inspect its transaction age.",
    ),
    "bad_rows": Rule(
        "data-quality", "rejected-input-rows",
        "failed",
        "rejected_rows", gt, 0,
        "The failed job's input validation reported a rejected row count of {measurement}.",
        "Inspect a quarantined sample and identify the first failed validation rule.",
    ),
}


MEASUREMENT_NAMES = {
    "elapsed_seconds": "the latest attempt's elapsed time",
    "timeout_seconds": "the configured execution timeout",
    "peak_memory_mb": "the latest attempt's peak worker memory",
    "memory_limit_mb": "the configured worker memory limit",
    "queue_age_seconds": "the job's current queue age",
    "retry_age_seconds": "the current retry lease age",
    "upstream_ready": "the required upstream partition's availability",
    "schema_mismatches": "the source schema mismatch count",
    "lock_age_seconds": "the destination lock's age",
    "rejected_rows": "the input validator's rejected row count",
}


@dataclass(frozen=True)
class Finding:
    signal: str
    diagnosis: str


@dataclass(frozen=True)
class Handoff:
    reason: str
    next_step: str


def assess(status: JobStatus, attempts: list[Attempt]) -> Finding | Handoff:
    numbers = [attempt.number for attempt in attempts]
    if sorted(numbers) != list(range(1, status.attempt_count + 1)):
        return Handoff(
            "The attempt history is missing entries or conflicts with the reported count.",
            "Retrieve the complete attempt history from the scheduler and reconcile its attempt count.",
        )

    latest = max(attempts, key=lambda attempt: attempt.number, default=None)
    if latest and status.signal and latest.signal and status.signal != latest.signal:
        return Handoff(
            "The job status and latest attempt report different failure signals.",
            f"Compare the scheduler status with the worker failure event for attempt {latest.number}.",
        )

    signal = status.signal or (latest.signal if latest else None)
    rule = RULES.get(signal)
    if rule is None:
        return Handoff(
            "The job metadata is missing a failure signal covered by the runbooks.",
            "Check the scheduler status and latest worker log for a failure code or error message.",
        )
    if status.state != rule.state:
        return Handoff(
            "The job state conflicts with the failure signal.",
            "Check the scheduler state history and identify the transition that emitted the failure signal.",
        )
    if rule.state == "failed" and (latest is None or latest.outcome != "failed"):
        return Handoff(
            "A failed latest attempt is required to confirm this failure signal.",
            "Retrieve the terminal outcome and failure record for the latest attempt.",
        )

    measurement = getattr(status, rule.measurement, None)
    if measurement is None and latest is not None:
        measurement = getattr(latest, rule.measurement, None)
    threshold_field = rule.threshold if isinstance(rule.threshold, str) else None
    threshold = getattr(status, threshold_field) if threshold_field else rule.threshold
    if measurement is None or threshold is None:
        missing = [rule.measurement] if measurement is None else []
        if threshold is None:
            missing.append(threshold_field)
        fields = " and ".join(MEASUREMENT_NAMES[field] for field in missing)
        return Handoff(
            f"Required diagnostic metadata is missing ({', '.join(missing)}).",
            f"Retrieve {fields} for this job and check the reported failure signal again.",
        )
    if not rule.condition(measurement, threshold):
        return Handoff(
            f"The recorded measurement conflicts with the failure signal ({rule.measurement}).",
            f"Verify {MEASUREMENT_NAMES[rule.measurement]} against the recorded failure event.",
        )
    if (
        signal in {"deadline", "memory"}
        and latest is not None
        and not latest.signal
        and latest.elapsed_seconds is not None
        and status.timeout_seconds is not None
        and latest.elapsed_seconds >= status.timeout_seconds
        and latest.peak_memory_mb is not None
        and status.memory_limit_mb is not None
        and latest.peak_memory_mb >= status.memory_limit_mb
    ):
        return Handoff(
            "The latest attempt reached both its execution timeout and worker memory limit without a cause code.",
            f"Compare the scheduler deadline and worker eviction timestamps for attempt {latest.number}.",
        )

    return Finding(signal, rule.diagnosis.format(
        measurement=measurement, threshold=threshold, attempt=latest.number if latest else None,
    ))
