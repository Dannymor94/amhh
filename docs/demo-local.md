# DEMO-01 — local synthetic stand, not a deployment
Use a disposable local PostgreSQL 17 database named `amhh_demo` and Python 3.13 environment. No existing database, personal data or public network exposure. The fixture refuses non-loopback hosts and nonempty DBs. Accounts have freshly generated shared demo-only password; no credentials committed. Never use the spike settings or this seed on a live site. CI verifies login and scopes; it is not a public hosted demo.

From the repo root, on the demo branch:
```sh
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock
export PGHOST=127.0.0.1 PGPORT=55432 PGUSER=amhh PGDATABASE=amhh_demo
export PGPASSWORD="$(openssl rand -hex 24)"
docker run -d --name amhh-demo-postgres -e POSTGRES_USER=amhh -e POSTGRES_DB=amhh_demo -e POSTGRES_PASSWORD="$PGPASSWORD" -p 127.0.0.1:55432:5432 postgres:17@sha256:97fb53376be3e4fb1a8a61421daa69dcc3bf2fa39bda3259f5245f9a455af1a9
# Wait until pg_isready inside this new container reports ready, then:
export DJANGO_SETTINGS_MODULE=spike.settings AMHH_DEMO=synthetic-only
python -m django migrate --noinput
umask 077
# Keep credentials outside repo, never publish or commit.
DEMO_CREDENTIALS="$(mktemp)"
python -m spike.demo_seed seed > "$DEMO_CREDENTIALS"
python -m spike.demo_seed verify "$DEMO_CREDENTIALS"
cat "$DEMO_CREDENTIALS"
python -m django runserver 127.0.0.1:8000 --noreload
```
In another terminal using the same environment, `python -m django automation_tick --watch` (stop with Ctrl-C). Browser: http://127.0.0.1:8000/login/. Roles: demo_admin (central), demo_rep (unit 2), demo_employer, demo_specialist, demo_teacher, five demo learners, demo_pending (unverified). Separate sessions or logout/login; no authorization bypass. Native member navigation has four main links, role links under "Ещё". The seed includes vacancy, freelance, learning, completed agreement, reviews, demand map, initiative, group and support. Demo data can be modified. Do not bind to public interfaces or use real member details. The local runbook is not executed on user's Mac; actual phone access needs a separate private, authenticated, TLS-protected demo setup. No VPS provisioned.