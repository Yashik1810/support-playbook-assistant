# Input data quality

## Rejected input rows

A positive rejected row count in a failed job indicates an input validation failure. Inspect a quarantined sample and identify the first failed validation rule. Record the affected partition, field, and rule ID. Compare rejection counts across partitions to determine whether the failure is localized.

## Sampling quarantine

Compare quarantined records across partitions and record the source partition where invalid data first appeared.
