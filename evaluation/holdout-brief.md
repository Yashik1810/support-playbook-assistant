# Independent holdout author brief

Write six synthetic ETL incidents for a support assistant that receives a ticket, job status, and attempt summaries. Use the eight Markdown runbooks in `playbook/data/runbooks/` as your reference. Please label the cases before seeing the assistant outputs or reviewing its implementation or existing test cases.

A suggested mix is two answerable incidents with overlapping symptoms, two incidents with missing or contradictory evidence, one incident with a stale or absent runbook, and one incident whose supported next step needs approval. You can vary the mix to reflect incidents you encounter.

For each case, supply:

- A unique synthetic job ID in the 9100–9199 range and the short ticket an engineer might file.
- The job state and status signal, if known, plus the attempt count and each attempt's outcome and signal. Include the relevant resource limits and observations with units. Leave unavailable fields blank and say which facts disagree.
- The expected outcome, either a cited diagnostic step, a manual handoff, or a proposed simulated action awaiting review. For a diagnosis, identify the runbook heading and the next step. For a handoff, say what the engineer should check next.
- A short rationale and any corpus change the case needs, such as removing one heading for a stale-runbook scenario.

Use synthetic identifiers and values throughout. Send the six cases to the project owner. The owner should keep both the inputs and labels out of retrieval tuning and run them on Day 4 after the main benchmark. Record holdout outcomes separately.
