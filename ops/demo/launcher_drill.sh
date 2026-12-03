#!/usr/bin/env bash
# CI-only test of the actual foreground launcher, not a production deploy.
set -euo pipefail
umask 077
[[ "${GITHUB_ACTIONS:-}" == true && "${CI:-}" == true ]]
work="$(mktemp -d)"
pid= state=
cleanup() {
  if [[ -n "$pid" ]]; then kill -TERM "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; fi
  rm -rf -- "$work"
}
trap cleanup EXIT
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=localhost' -addext 'subjectAltName=DNS:localhost' -keyout "$work/key.pem" -out "$work/cert.pem" > /dev/null 2>&1
export AMHH_DEMO=synthetic-only DEMO_HOST=localhost DEMO_CERT="$work/cert.pem" DEMO_KEY="$work/key.pem" DEMO_CA="$work/cert.pem"
export DEMO_LIFETIME_SECONDS=120
# Refuse an explicit remote Docker target before any Docker mutation.
if env -u DOCKER_CONTEXT DOCKER_HOST=tcp://127.0.0.1:1 bash ops/demo/launch.sh > "$work/refused.log" 2>&1; then
  echo 'Remote Docker endpoint unexpectedly accepted'; exit 1
fi
grep -q 'Local Unix-socket Docker context required' "$work/refused.log"
bash ops/demo/launch.sh > "$work/launcher.log" 2>&1 &
pid=$!
for i in $(seq 1 90); do
  if grep -q '^DEMO_READY ' "$work/launcher.log"; then break; fi
  if ! kill -0 "$pid" 2>/dev/null; then
    echo 'Launcher exited before ready'
    # Stage and source line only; never print raw logs or secrets.
    grep -E '^DEMO_STAGE_FAIL stage=[a-z_]+ line=[0-9]+$|^Local port [0-9]+ unavailable; no deployment attempted
  fi
  sleep 1
done
state="$(sed -n 's/^DEMO_READY state=\([^ ]*\) url=.*/\1/p' "$work/launcher.log")"
[[ -n "$state" && -d "$state" ]]
[[ "$(stat -c %a "$state")" == 700 ]]
[[ "$(stat -c %a "$state/accounts.json")" == 600 ]]
[[ "$(stat -c %a "$state/gate.txt")" == 600 ]]
base=https://localhost:18443
curl --silent --show-error --cacert "$DEMO_CA" --config "$state/curl-auth.conf" -c "$work/cookies" -o "$work/login.html" "$base/login/?role=demo_specialist"
grep -q 'value="demo_specialist"' "$work/login.html"
csrf="$(awk '$6=="csrftoken" {print $7}' "$work/cookies")"
password="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["password"])' "$state/accounts.json")"
code="$(curl --silent --show-error --cacert "$DEMO_CA" --config "$state/curl-auth.conf" -b "$work/cookies" -c "$work/cookies" -o /dev/null -w '%{http_code}' -H "Origin: $base" --data-urlencode "csrfmiddlewaretoken=$csrf" --data-urlencode 'username=demo_specialist' --data-urlencode "password=$password" "$base/login/")"
[[ "$code" == 302 ]]
[[ "$(curl -s --cacert "$DEMO_CA" --config "$state/curl-auth.conf" -b "$work/cookies" -o /dev/null -w '%{http_code}' "$base/me/")" == 200 ]]
[[ "$(curl -s --cacert "$DEMO_CA" --config "$state/curl-auth.conf" -b "$work/cookies" -o /dev/null -w '%{http_code}' "$base/operations/")" == 404 ]]
kill -TERM "$pid"
status=0
wait "$pid" || status=$?
pid=
[[ "$status" == 143 ]]
[[ ! -e "$state" ]]
python - <<'PY'
import socket
for port in (15432,18081,18443):
    with socket.socket() as s:
        s.settimeout(1)
        assert s.connect_ex(('127.0.0.1',port))!=0,port
PY
echo 'DEMO_LAUNCHER_PASS restricted_db=1 tls=1 role_scope=1 secrets_permissions=1 cleanup=1'
 "$work/launcher.log" || true
    exit 1
  fi
  sleep 1
done
state="$(sed -n 's/^DEMO_READY state=\([^ ]*\) url=.*/\1/p' "$work/launcher.log")"
[[ -n "$state" && -d "$state" ]]
[[ "$(stat -c %a "$state")" == 700 ]]
[[ "$(stat -c %a "$state/accounts.json")" == 600 ]]
[[ "$(stat -c %a "$state/gate.txt")" == 600 ]]
base=https://localhost:18443
curl --silent --show-error --cacert "$DEMO_CA" --config "$state/curl-auth.conf" -c "$work/cookies" -o "$work/login.html" "$base/login/?role=demo_specialist"
grep -q 'value="demo_specialist"' "$work/login.html"
csrf="$(awk '$6=="csrftoken" {print $7}' "$work/cookies")"
password="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["password"])' "$state/accounts.json")"
code="$(curl --silent --show-error --cacert "$DEMO_CA" --config "$state/curl-auth.conf" -b "$work/cookies" -c "$work/cookies" -o /dev/null -w '%{http_code}' -H "Origin: $base" --data-urlencode "csrfmiddlewaretoken=$csrf" --data-urlencode 'username=demo_specialist' --data-urlencode "password=$password" "$base/login/")"
[[ "$code" == 302 ]]
[[ "$(curl -s --cacert "$DEMO_CA" --config "$state/curl-auth.conf" -b "$work/cookies" -o /dev/null -w '%{http_code}' "$base/me/")" == 200 ]]
[[ "$(curl -s --cacert "$DEMO_CA" --config "$state/curl-auth.conf" -b "$work/cookies" -o /dev/null -w '%{http_code}' "$base/operations/")" == 404 ]]
kill -TERM "$pid"
status=0
wait "$pid" || status=$?
pid=
[[ "$status" == 143 ]]
[[ ! -e "$state" ]]
python - <<'PY'
import socket
for port in (15432,18081,18443):
    with socket.socket() as s:
        s.settimeout(1)
        assert s.connect_ex(('127.0.0.1',port))!=0,port
PY
echo 'DEMO_LAUNCHER_PASS restricted_db=1 tls=1 role_scope=1 secrets_permissions=1 cleanup=1'
