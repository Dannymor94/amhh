# PROD-04A — privacy and admission review (2026-12-14)

Status: engineering draft, not legal approval, no real member data. Do not remove the production admission hold. Existing export, privacy request, and synthetic minimization paths are reused; no new identity provider or automated deletion.

## Data inventory and treatment to approve
The schema inventory in spike/privacy_inventory.py classifies all managed models including Django auth/session and M2M link tables, without reading database rows. The test refuses unclassified models. This is coverage of declared model metadata, not proof of actual database schema, field sensitivity, complete erasure or compliance. Each future field addition needs human review. Review the following proposed treatment with the operator and qualified privacy reviewer:

| Data group | Purpose / minimum access | Proposed disposition requiring approval |
|---|---|---|
| Account, admission and membership | login and authorized community verification; own account and scoped representatives | close access on revocation; keep only independently justified admission evidence; define retention of rejected and abandoned registrations |
| Credentials, recovery and throttle | security, no plaintext password or recovery code retained | revoke sessions/recovery when appropriate; define short-lived security log/bucket retention; no secret values in export or support |
| Profile, avatar, draft, preferences | optional opportunities and discovery | user-editable or removable where independent; no required CV, phone, passport, employer or portfolio at registration |
| Shared activity and communications | collaboration, learning, disputes and counterparties' records | independent review of anonymization, necessary shared evidence, and third-party rights; no destructive cascade |
| Support, moderation, appeals, governance and audit | response, safety and accountability | scoped access, minimal content, separately approved lawful retention and operator accountability |
| Derived metrics, outbox, notifications, health | operational reliability | refresh/suppress identifying aggregates, expire transient records with tested rules; audit payloads for indirect identifiers |
| Reference and access configuration | skills, rules and permissions | remove orphaned personal references without damaging other users or permissions |

Also inventory host and reverse-proxy logs, PostgreSQL WAL and snapshots, offsite backups, monitoring and transport recipients, browser storage, user-supplied third-party data, operators' copies and any external processor. Actual target and data location unknown. No personal data in public GitHub or CI.

## Registration and recovery
Existing invitation is one-use and scoped, no auto approval. The candidate now sees own pending/rejected/unavailable status without exposing decision reasons or reviewer. Pending/rejected accounts may still use own-data page, not the market. Invite, password and profile remain independent. Before real admission, identify controller and contact, approved notices and lawful basis per purpose, rules version and acceptance evidence, age/minors policy, actual jurisdiction and storage location, separate optional choices. Do not claim blanket consent or require unnecessary identity documents. Adults-only pilot remains a proposal, not owner decision.

Recovery with saved one-time code already invalidates previous password-bound code and auth sessions; no-code recovery remains offline via known representative. Do not accept unsolicited email, phone or a new chat identity as proof. Before any assisted reset, approve evidence/identity proofing, scoped authority plus independent approval, expiry/replay/abuse limits, session revocation, audit and retention; never ask for passwords or recovery codes. No new public identity lookup or reset bypass.

## Deletion and backup restoration
Existing synthetic minimization blocks shared records; do not broaden it without policy approval. Design: separately protected deletion ledger outside database backups, restricted to opaque stable identifiers and minimal execution evidence; retention and access subject to review. Quarantine restored database with no application, worker or external traffic, reconcile deletions since backup, revalidate shared records and derived caches, validate credentials/roles, only then permit activation with independent sign-off. No automatic restore to live DB, no indiscriminate delete of old backups. This reconciliation is not yet implemented; real backup retention, ledger placement, lawful evidence preservation and verification remain blockers.

## Owner / operator decisions before pilot
Name accountable controller/operator and deputies, confirm host jurisdiction and data residency, qualified legal/security review of obligations, adult/minor eligibility, approved notice and terms, retention schedules and shared-record treatment, recovery authority, incident and deletion handling, remote encrypted backups and external monitoring, exact final UAT and explicit admission approval. No production authorization from this document or a green CI.
