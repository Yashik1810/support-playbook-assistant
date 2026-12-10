# Source schema drift

## Incompatible source schema

A failed job with source schema mismatches has input that differs from its pipeline contract. Diff incoming column names and types against the last accepted schema. Record the first incompatible field and the producer schema version that introduced the change.

## Schema rollout history

Check when the producer published the current contract and whether the consumer picked up that version.
