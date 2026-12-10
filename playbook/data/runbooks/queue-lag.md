# Scheduler queue lag

## Worker capacity backlog

For a job still queued after at least 300 seconds, inspect scheduler queue depth and available worker slots in its pool. Record the job's pool, queue age, queue depth, and available slots from the same scheduler snapshot. If the pool has free slots, inspect the job's queue placement and scheduling eligibility.

## Queue placement

Confirm that the scheduler routed work to the intended pool. Inspect the queue label on jobs awaiting dispatch.
