# Stale retries

## Expired retry lease

A retry lease is stale when its age reaches 900 seconds while the job is retrying. Check the previous worker heartbeat and review restarting the stale attempt after confirming the previous worker is inactive.

## Retry cadence

Compare scheduler backoff with retry start timestamps to explain pauses between attempts.
