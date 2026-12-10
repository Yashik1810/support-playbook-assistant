# Destination locks

## Destination lock contention

For a failed job whose destination lock age reaches 120 seconds, identify the lock holder and inspect its transaction age. Record the destination table, blocking session or transaction ID, and when the wait began. Use those details to locate the owner of the blocking workload.

## Open transactions

Review the destination transaction history to determine which workload opened a long-running transaction.
