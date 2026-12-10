# Stale retries

## Expired retry lease

A retry lease is stale when its age reaches 900 seconds while the job is retrying. Match the previous worker heartbeat to the attempt that owns the lease. Record the attempt number and last heartbeat time. Confirm the worker is inactive before approving a simulated restart.

## Retry cadence

Compare scheduler backoff with retry start timestamps to explain pauses between attempts.
