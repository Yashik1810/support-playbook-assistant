# Worker memory failures

## Worker memory limit

An out of memory failure is supported when peak worker memory reaches the job's configured memory limit. Compare peak usage across partitions to identify skew. Record the peak and configured limit in MB for the same worker and attempt. If memory pressure is concentrated in a single partition, investigate its size before proposing a simulated worker memory increase.

## Memory sampling gaps

A missing peak memory sample leaves the worker limit diagnosis unconfirmed. Check whether resource telemetry arrived for the latest attempt.
