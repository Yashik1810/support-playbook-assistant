# Upstream delays

## Missing upstream partition

When the dependency reports the required upstream partition is unavailable, check the producer watermark for that expected partition. Record the partition key and the latest published partition, then check the producer's most recent completion status.

## Producer schedule

Confirm the expected producer schedule and identify the owner when its published watermark stops advancing.
