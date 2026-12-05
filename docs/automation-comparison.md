# AUTO-01 — bounded experiment

Baseline: PostgreSQL transactional outbox with leases and increasing fencing token; internal receipt and status are committed together. Q2 is not a baseline dependency. The optional CI probe installs the published Q2 1.11.1 release under the baseline version constraints, exercises its ORM broker only, and compares a stale acknowledgement with an outbox token. It does not exercise qcluster, throughput, scheduling or production delivery.

Decision criterion: keep business state in PostgreSQL regardless of trigger; prefer the simpler worker if it meets operational requirements. A Q2 trigger may be added when measured scheduling/operations benefits justify it. No signed pickle queue is required by the baseline.

Known gaps: the test-only acknowledgement helper is not a worker API; no external effects, provider reconciliation, operator retry workflow, complete scheduler, monitoring, real authorization HTTP boundary or production migrations. The scoped revoke rule is a candidate, not an approved organization policy. The 5 attempts and backoff are engineering defaults for the spike, not product SLA.

Dependency audit: pip-audit checks only the five baseline packages against known advisories. It is not a comprehensive vulnerability, license, artifact integrity or supply-chain audit. Optional Q2 dependencies are not admitted to the baseline.
