# Job execution timeouts

## Execution deadline exceeded

When the latest failed attempt's elapsed seconds reach the configured execution timeout, compare stage timings to find which stage consumed the timeout budget. Check elapsed wall time against the deadline for that attempt.

## Slow dependency calls

Compare dependency wait time with local execution time. A slow upstream call can inflate a stage's runtime without confirming that the job exhausted its execution deadline.
