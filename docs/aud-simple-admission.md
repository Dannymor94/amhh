# SIMPLE-D — production admission gates

Scope: branch ux/aud-simple-v1, issue #5; release issue #4. Synthetic environment only. No merge, deploy, real accounts or real personal data.

## D10 Contacts
Current rule: one opt-in request and one optional answer; blocks close pending introductions and preserve authorized history. Shared participant identity projection masks hidden, inactive, moderated and mutually blocked profiles. No new messaging rights. Further messaging requires an explicit design decision (mutual consent, revocation, rate limits, moderation, retention and privacy export); do not add unrestricted direct messages.

## D11 Recovery
Current one-time code is password-hash-bound and invalidated on use or replacement. Explicit copy button uses browser clipboard only after click; no code stored in localStorage. Missing code: contact known representative offline; no operator bypass or automatic reset. Before assisted recovery: approve identity-verification evidence, authority and independent approval, account/session revocation, audit, abuse prevention and minimum retention. A separate workflow must be tested before activation.

## D13 Lifecycle
Rejected or withdrawn application is terminal for this listing; show alternatives. Capacity counts accepted applications cumulatively; mutual cancellation does not release a slot under the current contract. Before changing rules: decide whether cancellation releases capacity, how reopened listings handle revisions, invitation invalidation, quotas and audit; require concurrent acceptance/cancellation tests. No silent policy change.

## D14 Admission (all mandatory before real-data pilot)
- Exact candidate SHA: architecture and browser CI both green, including launcher, HTTPS, migration, restoration, autonomy and application flows.
- Physical owner UAT on Mac and phone, 200% zoom, mobile keyboard, all core journeys, no blocking defects.
- Independent security/privacy review; data inventory, notices, legal basis, consent, minors policy, retention/deletion including backups and restoration reconciliation.
- Host/operator/DBA approval: separate database and least-privilege role on shared PostgreSQL, no alteration of neighboring services, private HTTPS perimeter, credentials and recovery procedures.
- Verify off-host backups and restore on target-like infrastructure, monitoring/alerts, load and concurrent writes, operational ownership and continuity for 90 days.
- Governance, funding and licensing decisions documented; explicit owner approval for merge, deployment and real-data admission.
- Rollback plan and evidence recorded; no automatic launch on green CI alone.

Current known limitation: launcher drill at 44ce0c8 failed on redundant PostgreSQL image pull; changed to exact digest cache with bounded retries and allowlisted diagnostics. Root registry error not captured. Recheck exact final SHA. 
