# Scheduler queue lag

## Worker capacity backlog

For a job still queued after at least 300 seconds, inspect scheduler queue depth and available worker slots in its pool. Compare pool capacity with the queued workload.

## Queue placement

Confirm that the scheduler routed work to the intended pool. Inspect the queue label on jobs awaiting dispatch.
