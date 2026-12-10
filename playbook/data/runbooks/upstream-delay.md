# Upstream delays

## Missing upstream partition

When the dependency reports the required upstream partition is unavailable, check the producer watermark for that expected partition.

## Producer schedule

Confirm the expected producer schedule and identify the owner when its published watermark stops advancing.
