# Job execution timeouts

## Execution deadline exceeded

When the latest failed attempt's elapsed seconds reach the configured execution timeout, compare stage timings to find which stage consumed the timeout budget. Use the latest attempt ID to collect its start time, deadline, and stage start and finish times. Start with the stage that was active at the deadline. Record the stage name and the share of elapsed time it consumed.

## Slow dependency calls

Compare dependency wait time with local execution time. A slow upstream call can inflate a stage's runtime without confirming that the job exhausted its execution deadline.
