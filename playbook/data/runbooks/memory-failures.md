# Worker memory failures

## Worker memory limit

An out of memory failure is supported when peak worker memory reaches the job's configured memory limit. Compare peak usage across partitions to identify skew. Review a worker memory increase when the processing workload needs a higher limit.

## Memory sampling gaps

A missing peak memory sample leaves the worker limit diagnosis unconfirmed. Check whether resource telemetry arrived for the latest attempt.
