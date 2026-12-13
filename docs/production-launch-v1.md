# PROD-01–07 — production launch package
Approved by owner 2026-12-13 in chat ("ок го" after PROD-GATE audit). Product baseline 9749641daba40c182cf7ced497f660352ba6164a, UAT-R2 helpers 76eb9ad. Canonical release issue #4, audit comment 7679381268. Scope approval is not permission to deploy, admit real data, decide legal policy or alter unrelated PostgreSQL services.

| Gate | Delivery | Acceptance |
|---|---|---|
| PROD-01 | Production-specific configuration, restricted shared PostgreSQL, separate amhh DB/role, existing HTTPS proxy | Fail closed on wrong DB/role, no global changes, no demo entry/seed, secure cookies, rate/body limits; target version/ACL/HBA/TLS/host checks |
| PROD-02 | Minimal invitation registration, pending approval, safe recovery | Single-use invitation link, manual fallback, explicit approval, scope/race/expiry/revocation tests; legal/age flow and recovery policy separately approved |
| PROD-03 | Feedback from every active-member screen | One direct action, compact form, committed receipt, scoped history, admin response/notification, access assistance before login without exposing private data |
| PROD-04 | Privacy, retention, shared record treatment, governance | Approved policies and real-data procedures, backup reconciliation, qualified legal/security review; no personal records in public repo/CI |
| PROD-05 | Provision/update/status, external alerts, backup/restore | Existing PG only, isolated synthetic stage on target host, actual restart, off-host encrypted backup and verified restore, controlled rotation, load and rollback |
| PROD-06 | Final UAT and security review | Exact architecture and UX CI, physical Mac/phone and slow connection, fix pending/nonce issues, independent review |
| PROD-07 | Controlled real-member pilot, then expansion | All applicable gates passed and explicit owner admission/deploy decision |

## Work order
A1: registration and feedback entry/receipt first, no schema changes. A2: registration identity/status and support response, idempotency, recovery assistance subject to policy. B: production DB/perimeter adapter and install/update/status preflight; never run it on a live host in CI. C: privacy and operations closure. D: target synthetic stage and final acceptance. E: limited real pilot only after explicit GO.
Preserve existing invitation hash, expiry and scope; no auto approval. Keep six desktop navigation links and five mobile links; header feedback shortcut, no overlay. No new dependency or public external service by default. No automatic migration on service restart. Separate DB owner/migration authority from runtime if feasible; do not blindly revoke PUBLIC from neighboring DBs. Stage remains synthetic-only. Proposed initial retention, RPO/RTO, pilot size and adults-only rule are not legal or operational sign-off. LIVE-B polling not a mandatory pilot dependency.
Record exact revisions and test outcomes in issue #4; do not label unrun tests PASS. No merge/deploy in this work package without explicit authorization.
