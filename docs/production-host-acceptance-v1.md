# PROD-05E / PROD-06 — host acceptance, 2026-12-14

## Frozen baseline
9083f2ada811b2b2fdd2f2a3cf92811399ddef4c passed all four exact CI workflows: architecture 49304142015 (261 Django tests, 10 policy checks, 4 browser regressions; shared-db and dependency jobs green), UX 49304142081 (19 core UX scenarios, both chat stages, registration and feedback), full schema 49304142031 (guarded maintenance, replay, composed perimeter, backup restoration and monitoring), offline release staging 49304142669. These are synthetic acceptance results, not approval of real data or host. The subsequent host-preflight branch must receive its own test results.

## Read-only inventory on selected server
After the owner authorizes access and the DBA verifies the actual endpoint, use a checkout of the exact reviewed revision. No package installation, service changes, database creation or network scanning in the following commands. The first command is read-only and can run without DB credentials:
```sh
python3 -m ops.production_host_preflight /opt
```
In the existing authorized DBA session, select the verified PostgreSQL maintenance database postgres and use the read-only ops/production_db_preflight.sql (see docs/production-db-preflight.md). For an authorized psql CLI configuration, save only the numeric/boolean report privately:
```sh
umask 077
psql -X -qAt -v ON_ERROR_STOP=1 -d postgres -f ops/production_db_preflight.sql > amhh-db-preflight.json
python3 -m ops.production_host_preflight /opt amhh-db-preflight.json
```
Do not send credentials, environment dumps, HBA contents, host addresses or member data to public GitHub. Verify that /opt is on the intended filesystem; choose an existing alternative if necessary. This tool reports only local platform, client major versions, available memory/disk/CPU, a snapshot of TCP listeners on 18081/18082, presence of reserved AM HH paths, findings and DB capacity snapshot; no DB connection from Python. It does not enumerate service processes/accounts or prove ownership, external reachability or available ports after the snapshot. A candidate result is never authorization. Preliminary sizing review thresholds (1 GiB available memory, 3 GiB free disk, 7 ordinary DB connection slots) are engineering defaults, not measured production resource requirements. Check actual neighboring peak load and backup growth. Existing paths/roles/DB mean review, never automatic adoption/deletion; even an existing approved staging installation will intentionally flag. No automatic change to neighboring database ACLs.

## Release sequence
1. Qualified host/DBA reviews platform, ownership, HBA/TLS, ACL isolation, capacity, existing proxy and target identity. If existing PG !=17, qualify actual major before installing; no new DB instance by default.
2. On the existing server provision only isolated synthetic amhh_stage using the prior shared-stage adapter, with private HTTPS and independent reviewer authentication. No real data. Inspect actual systemd units/restart, bounded load, native mobile use and off-host encrypted restore and alert delivery. Stage adapter uses a different role contract from production; this is not equivalent to the full production role test in CI.
3. Separately approve real production configuration, privacy notice/terms, age and recovery policy, deletion ledger/reconciliation, operator/deputies, remote backup and monitoring, independent security review and physical owner UAT. Current code explicitly rejects real admission; do not bypass by setting CI variables on a host.
4. Only after explicit authorization: create dedicated amhh DB/roles on existing instance; stage exact approved immutable release using frozen wheel set; stop/drain services; enable migration role temporarily; migrate and verify scoped grants; disable migration role and close its sessions; verify runtime isolation; install reviewed service and proxy configuration; start closed service, smoke and monitor. No automatic seed or migration on restart.
5. Update only after verified backup from current release (quiesce writes before final recovery point if needed), drain, explicit migration, runtime checks, switch reviewed release pointer, restart and verify. On failure keep service stopped; code-only rollback only with proven schema compatibility, never blindly restore over newer writes. Remote restore to quarantined isolated DB must reconcile approved deletion ledger before admission.

## Additional guard findings
Runtime now also requires migration role NOLOGIN, no migration sessions, exact connection limit 1, sequence USAGE+SELECT and no UPDATE. The SELECT grant is needed for pg_dump; earlier USAGE-only provisioning text is superseded. New negative cases exercise active migration login and missing sequence SELECT against the full schema; the separate legacy guard drill has been aligned but is not independently rerun by this workflow. The DBA must coordinate service stop and role transitions, and review grant options, actual schema/column/function/default privileges separately.

## HOLD
No real host inspected, no operational credentials or domain configured, no production deployment authorized. Public ingress per-client protection, actual TLS/systemd, remote encrypted backups and external observer, retention/privacy/recovery policy and technical restoration reconciliation, physical UAT, independently reviewed final revision and owner GO remain mandatory. This document and preflight are not a complete automated installer.
