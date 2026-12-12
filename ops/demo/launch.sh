#!/usr/bin/env bash
# Disposable synthetic demonstration; foreground supervisor, loopback only.
set -Eeuo pipefail
stage=preflight
trap 'echo "DEMO_STAGE_FAIL stage=$stage line=$LINENO" >&2' ERR
umask 077
cd "$(dirname "$0")/../.."
[[ "${AMHH_DEMO:-}" == synthetic-only ]] || { echo 'Explicit AMHH_DEMO=synthetic-only required'; exit 2; }
[[ "$EUID" != 0 ]] || { echo 'Run as a non-root dedicated user'; exit 2; }
: "${DEMO_HOST:?Certificate hostname required}"
: "${DEMO_CERT:?Absolute certificate path required}"
: "${DEMO_KEY:?Absolute key path required}"
: "${DEMO_CA:?Absolute trusted CA bundle path required}"
[[ "$DEMO_HOST" =~ ^[a-z0-9][a-z0-9.-]*$ ]]
for file in "$DEMO_CERT" "$DEMO_KEY" "$DEMO_CA"; do
  [[ "$file" == /* && -f "$file" && -r "$file" ]]
done
export DEMO_PORT=18443 DEMO_BIND=127.0.0.1
export PGHOST=127.0.0.1 PGPORT=15432 PGDATABASE=amhh_demo PGUSER=amhh_demo_app
export DJANGO_SETTINGS_MODULE=spike.demo_settings
export AMHH_DEMO_ORIGIN="https://$DEMO_HOST:$DEMO_PORT"
lifetime="${DEMO_LIFETIME_SECONDS:-28800}"
[[ "$lifetime" =~ ^[0-9]{1,5}$ ]] && (( lifetime >= 60 && lifetime <= 28800 ))
for cmd in docker python curl openssl; do command -v "$cmd" >/dev/null; done
[[ "$(uname -s)" == Linux ]] || { echo 'Dedicated Linux environment required'; exit 2; }
# Host networking must refer to this host, not an SSH/TCP Docker context.
endpoint="${DOCKER_HOST:-}"
if [[ -z "$endpoint" || -n "${DOCKER_CONTEXT:-}" ]]; then
  endpoint="$(docker context inspect "$(docker context show)" --format '{{.Endpoints.docker.Host}}')"
fi
[[ "$endpoint" == unix://* ]] || { echo 'Local Unix-socket Docker context required'; exit 2; }
python -m pip check
python -c 'import django,psycopg,gunicorn'
# Fail on occupied local ports. Never attach to existing services.
python - <<'PY'
import socket
for port in (15432,18081,18443):
    with socket.socket() as sock:
        # Permit rebinding after closed connections, not an active listener.
        sock.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
        try: sock.bind(('127.0.0.1',port))
        except OSError: raise SystemExit(f'Local port {port} unavailable; no deployment attempted')
PY
work="$(mktemp -d)"
prefix="amhh-demo-$(python -c 'import secrets; print(secrets.token_hex(8))')"
db_id= proxy_id= app_pid= worker_pid=
cleanup() {
  set +e
  for pid in "$worker_pid" "$app_pid"; do
    if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null; fi
  done
  for id in "$proxy_id" "$db_id"; do
    if [[ "$id" =~ ^[a-f0-9]{64}$ ]]; then docker rm -f -v "$id" >/dev/null 2>&1; fi
  done
  rm -rf -- "$work"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
rand() { python -c 'import secrets; print(secrets.token_hex(32))'; }
export AMHH_SECRET_KEY="$(rand)" AMHH_PROXY_TOKEN="$(rand)" PGPASSWORD="$(rand)"
export DEMO_GATE_USER=reviewer
gate_password="$(rand)"
export POSTGRES_PASSWORD="$(rand)"
pg_image='postgres:17@sha256:97fb53376be3e4fb1a8a61421daa69dcc3bf2fa39bda3259f5245f9a455af1a9'
proxy_image='caddy@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0'
stage=images
# A digest-pinned image already present locally is the exact requested image.
# Avoid a redundant registry request (especially after the perimeter drill).
ensure_image() {
  local image="$1" label="$2" attempt
  if docker image inspect "$image" >/dev/null 2>&1; then
    echo "DEMO_IMAGE_READY name=$label source=local"
    return 0
  fi
  for attempt in 1 2 3; do
    if docker pull "$image" >/dev/null 2>&1 && docker image inspect "$image" >/dev/null 2>&1; then
      echo "DEMO_IMAGE_READY name=$label source=pull"
      return 0
    fi
    echo "DEMO_IMAGE_RETRY name=$label attempt=$attempt" >&2
    if [[ "$attempt" != 3 ]]; then sleep "$((attempt * 2))"; fi
  done
  echo "DEMO_IMAGE_FAIL name=$label reason=pull_or_inspect" >&2
  return 1
}
ensure_image "$pg_image" postgres
ensure_image "$proxy_image" caddy
stage=database
db_id="$(docker run -d --name "$prefix-db" -e POSTGRES_PASSWORD -e POSTGRES_USER=postgres -e POSTGRES_DB=postgres -p 127.0.0.1:15432:5432 "$pg_image")"
for i in $(seq 1 40); do
  if docker exec "$db_id" pg_isready -h 127.0.0.1 -U postgres -d postgres >/dev/null 2>&1; then break; fi
  sleep 1
done
docker exec "$db_id" pg_isready -h 127.0.0.1 -U postgres -d postgres >/dev/null
# Generated hex only; no real user input in SQL. Dedicated application role owns
# the disposable database, but cannot create roles or databases or bypass RLS.
docker exec -i "$db_id" psql -X -v ON_ERROR_STOP=1 -U postgres -d postgres >/dev/null <<SQL
CREATE ROLE amhh_demo_app LOGIN PASSWORD '$PGPASSWORD' NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
CREATE DATABASE amhh_demo OWNER amhh_demo_app;
SQL
unset POSTGRES_PASSWORD
python - <<'PY'
import os,psycopg
with psycopg.connect() as c:
    row=c.execute("SELECT current_user,current_database(),rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls FROM pg_roles WHERE rolname=current_user").fetchone()
    assert row==('amhh_demo_app','amhh_demo',False,False,False,False,False),row
PY
stage=migrate_and_seed
python -m django check --deploy --fail-level WARNING
python -m django migrate --noinput > "$work/migrate.log"
python -m spike.demo_seed seed > "$work/accounts.json"
# django.test.Client uses HTTP and testserver, intentionally not allowed by demo settings;
# perimeter smoke below verifies actual HTTPS instead.
stage=application
python -m gunicorn spike.demo_wsgi:application --bind 127.0.0.1:18081 --workers 2 --timeout 30 --access-logfile /dev/null > "$work/app.log" 2>&1 &
app_pid=$!
python -m django automation_tick --watch --interval 5 > "$work/worker.log" 2>&1 &
worker_pid=$!
stage=proxy
export DEMO_GATE_HASH="$(docker run --rm "$proxy_image" caddy hash-password --plaintext "$gate_password")"
proxy_id="$(docker run -d --name "$prefix-proxy" --network host --env DEMO_HOST --env DEMO_PORT --env DEMO_BIND --env DEMO_GATE_USER --env DEMO_GATE_HASH --env AMHH_PROXY_TOKEN -v "$PWD/ops/demo/Caddyfile:/etc/caddy/Caddyfile:ro" -v "$DEMO_CERT:/certs/cert.pem:ro" -v "$DEMO_KEY:/certs/key.pem:ro" "$proxy_image")"
printf 'user = "%s:%s"\n' "$DEMO_GATE_USER" "$gate_password" > "$work/curl-auth.conf"
printf '%s\n' "$DEMO_GATE_USER" "$gate_password" > "$work/gate.txt"
stage=tls_probe
base="$AMHH_DEMO_ORIGIN"
tls=(--noproxy '*' --cacert "$DEMO_CA" --resolve "$DEMO_HOST:$DEMO_PORT:127.0.0.1" --connect-timeout 2 --max-time 5)
for i in $(seq 1 30); do
  code="$(curl -s "${tls[@]}" -o /dev/null -w '%{http_code}' "$base/login/" || true)"
  [[ "$code" == 401 ]] && break
  kill -0 "$app_pid" "$worker_pid"
  sleep 1
done
[[ "$code" == 401 ]]
[[ "$(curl -s "${tls[@]}" --config "$work/curl-auth.conf" -o /dev/null -w '%{http_code}' "$base/login/")" == 200 ]]
[[ "$(curl -s --noproxy '*' -H "Host: $DEMO_HOST" -H 'X-Forwarded-Proto: https' -o /dev/null -w '%{http_code}' http://127.0.0.1:18081/login/)" == 403 ]]
stage=health
python ops/health_probe.py > "$work/health.json"
echo "DEMO_READY state=$work url=$base/login/"
echo 'Credentials in gate.txt and accounts.json. Local access only. Ctrl-C to stop and erase this demo.'
stage=supervisor
deadline=$((SECONDS+lifetime))
while (( SECONDS < deadline )); do
  kill -0 "$app_pid" "$worker_pid" || { echo 'Demo process stopped'; exit 1; }
  for id in "$db_id" "$proxy_id"; do
    [[ "$(docker inspect --format '{{.State.Running}}' "$id")" == true ]] || { echo 'Demo container stopped'; exit 1; }
  done
  sleep 2
done
echo 'Demo lifetime expired'
