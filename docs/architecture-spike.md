# Architecture spike v0.3 — synthetic only

Candidate: Python 3.13, Django 5.2 LTS, PostgreSQL 17; modular monolith. Only a narrow bilateral freelance path is implemented. Employment and education remain separate domain policies; do not infer completion from silence.

## ARCH-01–04
- Membership verification independent of authentication; scoped object policies; no blanket access to correspondence. Pure predicates do not replace authenticated request authorization.
- Shared Listing/Application; Agreement has separate lifecycle. Capacity serialized via parent row lock; unique application/confirmation keys; version checks.
- Transactional completion event; outbox leases and increasing fencing token; acknowledgement conditional on current token and lease. No external provider calls. No exactly-once delivery claim.
- Open: membership revocation races, real identity and views, revision-changing service, multi-participant agreement, retention, review uniqueness, retries/backoff and exhausted attempts, recovery, full concurrency tests, production migrations, separate domain rules.
- Q2 and FSM-2 conditional; do not import entire donor applications. Compare simpler worker with Q2 after baseline tests.
- No production credentials, real data, deployment or provider calls. Requirements ranges are not a lockfile; record resolved versions, scan and pin before architecture admission.

## Run
```sh
python -m unittest -v test_policy
python -m pip install -r requirements.in
# Set PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE for an isolated PostgreSQL with CREATEDB.
python -m django test spike --settings=spike.settings -v 2
```

10 pure policy tests; 8 sequential PostgreSQL scenarios authored. Runtime integration evidence must come from actual CI logs, not test counts. The 24 architecture gates are not yet signed off. Full-scale development HOLD.
