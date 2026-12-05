# RC2 acceptance matrix — synthetic candidate only

## Evidence update — 2026-12-05

Frozen source e715a02e732a4144a515ac26af842e677914087d, [CI 47526774835](https://github.com/Dannymor94/amhh/actions/runs/47526774835), all 3 jobs PASS, 10+191+2+4=207 tests, 384 UI assertions, both 90-day simulations, ROLE_BARRIER_PASS and RELEASE_BOUNDARY_PASS. SF-02/SF-06 five regressions passed. Independent review absent at capture. This documentation-only branch does not advance source PR #1. See [consolidated report](project-completion-report.ru.md) and [host handoff](https://github.com/Dannymor94/amhh/pull/1#issuecomment-7439129639). RC2-01 PASS for frozen source; RC2-02 onward remains gated.

## Historical evidence baseline and change control
Historical FIX-B baseline: `2592d61c95408d28e6281e9a56bb4b590079f571`, [CI 47504927373](https://github.com/Dannymor94/amhh/actions/runs/47504927373), 3/3 jobs PASS, 10 policy +180 server +2 optional Q2 +4 browser tests =196 test methods; 64 screen-role cases ×4 widths +128 theme checks =384 UI assertions, not 384 independent feature acceptance tests. Both 90-day virtual simulations pass (25 skipped scheduler days). Sequential synthetic sample 300 members, 300 profiles, 3000 listings, 6000 applications: search 27.3ms/7 queries, guide 15.2ms/18, cold tick 595.0ms/87, warm tick 17.6ms/52. These are one runner measurement, not production SLO or concurrency evidence.

FIX-C implementation `e4bcd1436390455df4885b451e1324eab9491686`: current approved budget marker and report revision/review provenance, explicit HTTP409 retry for visible groups and assigned tickets after reauthorization, capacity-filtered recipient list. Three regression methods added; final exact HEAD CI must be observed before admission. This dossier does not pre-approve any later commit.

## Original architecture gates: refreshed evidence mapping
D = direct synthetic evidence for the stated scope; P = partial evidence or limitation; O = open. These are evidence grades, not sign-off or independent audit.

| Gate | Grade | Evidence / residual |
|---|---|---|
| A01 Unverified account denied closed data | D | test_membership, test_integration, browser pending role |
| A02 Representative unit scope | D | test_membership, test_member_lifecycle |
| A03 Foreign correspondence denied | D | test_conversations, test_worker_http |
| A04 Revoked membership denied subsequent access | D | test_member_lifecycle, test_worker_http; already executing requests not cancelled |
| A05 IDOR denied | D | test_hardening, scoped agreement and workspace checks; not a complete pentest |
| A06 Deletion propagates to derived views | P | test_privacy_minimize, test_map, test_metrics; narrow synthetic minimization only, shared records block, old backups not reconciled |
| A07 Concurrent application uniqueness | D | test_concurrency |
| A08 Concurrent editing no lost update | D | test_concurrency, test_listing_edit, test_account, revisioned group regression |
| A09 Capacity constraints | D | test_concurrency, test_learning, test_group_race; cancellation does not release cumulative agreement capacity |
| A10 Archive preserves active agreement | D | test_autonomy, test_lifecycle |
| A11 Amendment requires bilateral confirmation | D | test_conversations, test_disputes |
| A12 Dispute prevents automatic success | D | test_disputes, test_cancellation |
| A13 Event write survives interruption | D | test_operational, test_worker_http |
| A14 Duplicate scheduler execution safe | D | test_autonomy, test_worker_http |
| A15 Expired worker lease reclaim | D | test_recovery, test_worker_http |
| A16 Stale worker fenced | D | test_recovery, test_autonomy |
| A17 Missed scheduler runs no notification avalanche | D | test_market_auto, rolling match budget and 60-day outage scenario; not every notification category subject to same budget |
| A18 Failed events recoverable | D | test_worker_http, admin retry scope |
| A19 Database and user files restored | P | shared stage fresh-DB restore, verified local copy; no user upload feature, actual offsite restore absent |
| A20 Restart after host outage | P | real Gunicorn/worker process restart on isolated CI, not VPS/systemd boot |
| A21 External provider outage | P | alert adapter mock tests; no configured external receiver or independent watcher |
| A22 Queue overflow detected | D | test_worker_http, capped handoff and backlog indicators |
| A23 Migration preserves data | D | populated legacy market schema upgrade + synthetic shared DB migration drills; actual host upgrade not run |
| A24 90 days founderless | D | baseline and extended state-clock simulations including human decisions; no real uptime/governance guarantee |

Evidence labels intentionally limited to synthetic tests. A06 remains a production blocker even with partial derived-state evidence.

## Product integration gates
G01 registration/verification; G02 six intents; G03 explainable matches; G04 scoped applications; G05 bilateral terms/messages; G06 confirmed outcomes; G07 watches/lifecycle; G08 voluntary learning; G09 map; G10 operations: synthetic evidence present in test_integration, test_market, test_market_auto, test_learning, test_conversations, test_operations and browser_probe. G11 process restart: CI direct, actual host partial. G12 mobile: Chromium width/theme checks direct, physical smartphone and representative UAT open. No formal 12/12 admission until practical acceptance.

## Supply chain (reconstructed checklist, original six exact gate wordings unavailable)
Pinned runtime versions, scoped vulnerability scan, platform compatibility and wheel SHA256/SBOM replay have CI evidence. Native libraries/OS/image scanning, first-publisher provenance, project license, redistribution obligations and upgrade responsibility remain open. Linux x86_64 CPython 3.13 only for frozen wheel lock; different host requires reviewed lock.

## Admission checklist (human/DBA authorization required)
| ID | Criterion | Status |
|---|---|---|
| RC2-01 | Exact final SHA, 3/3 CI including current fixes and preserved evidence | PASS for frozen source e715a02; new source SHA requires exact verification |
| RC2-02 | Independent code/security review; no unresolved blocking findings for closed stage | Pending |
| RC2-03 | Read-only VPS inventory, platform, free disk/RAM/CPU, port, existing proxy | Pending |
| RC2-04 | DBA confirms PostgreSQL17, ACL/HBA/TLS/connection budget, separate stage DB role, no neighbor changes | Pending |
| RC2-05 | Root-owned release, restricted service account, frozen dependencies, explicit synthetic opt-ins, private HTTPS outer auth | Pending |
| RC2-06 | Explicit migration, private synthetic seed, actual systemd boot/restart, smoke scoped roles | Pending |
| RC2-07 | Verified backup, offhost transfer/isolated restore, retention/rollback and external health watcher | Pending |
| RC2-08 | Physical smartphone and representative UAT; realistic concurrent workload | Pending |
| RC2-09 | Privacy, shared records, restore suppression/retention, emergency admin succession, financial/moderation rules, licensing | Pending production gate |

## UAT tasks — disposable synthetic accounts only
1. Pending member requests approval; representative confirms only own unit; revoked member and unrelated user cannot view private correspondence.
2. Publish six demand/offer intents, save search, edit/preview/archive/renew, stale reply reconfirmation, confirm accepted terms unchanged.
3. Two parties agree, exchange messages, amend, propose milestone, dispute or mutually cancel; ensure no fabricated outcomes.
4. Create managed course, fill last seat concurrently, waitlist, withdraw, confirm attendance, stale form refresh, interrupted/missed group history.
5. Assign, transfer and independently appeal; test no available substitute and capped queue; confirm earlier reviewer cannot reverse independent decision.
6. Publish and independently approve budget, compare historical approved versions and report provenance; reject stale approvals.
7. Test startup, restart, backup and recovery under agreed resource limits; no production DB connections or data.
8. Test phone widths, dark theme, keyboard navigation, empty states, recovery, error messages. Record exact SHA, role, device, steps, result, sanitized evidence; no passwords, real identities or tokens in public issues.

## Decision
Functional scope freeze. No production authorization. Closed synthetic stage remains HOLD until required technical/host approvals; disposable CI demo evidence retained. Do not select legal/privacy policy or create emergency elevated accounts implicitly. See deploy-prep and rel-privacy. Merge/deploy separate explicit owner decisions.
