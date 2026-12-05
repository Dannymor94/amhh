#!/usr/bin/env bash
# Synthetic CI only. No public bind, no deployment, no uploaded credentials.
set -euo pipefail
umask 077
[[ "${GITHUB_ACTIONS:-}" == true && "${CI:-}" == true ]]
[[ "${POSTGRES_CONTAINER:-}" =~ ^[a-f0-9]{64}$ ]]
work=$(mktemp -d)
proxy="amhh-proxy-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
app_pid=
cleanup() {
  if [[ -n "$app_pid" ]]; then kill "$app_pid" 2>/dev/null || true; wait "$app_pid" 2>/dev/null || true; fi
  docker rm -f "$proxy" >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
export PGHOST=127.0.0.1 PGPORT=5432 PGUSER=amhh PGPASSWORD=synthetic PGDATABASE=amhh_demo AMHH_DEMO=synthetic-only
export DJANGO_SETTINGS_MODULE=spike.demo_settings
export AMHH_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(64))')"
export AMHH_PROXY_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
export DEMO_HOST=localhost DEMO_PORT=18443 DEMO_BIND=127.0.0.1
export AMHH_DEMO_ORIGIN=https://localhost:18443
export DEMO_GATE_USER=reviewer
gate_password="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker exec -i "$POSTGRES_CONTAINER" createdb -U amhh amhh_demo
python -m pip install -c requirements.lock -r requirements.demo.txt
python -m pip check
python -m django check --deploy --fail-level WARNING
# Invalid demo environments must fail before serving any request.
if env -u AMHH_SECRET_KEY python -m django check > "$work/invalid.log" 2>&1; then
  echo 'Missing secret accepted'; exit 1
fi
if PGDATABASE=amhh python -m django check > "$work/invalid.log" 2>&1; then
  echo 'Wrong database accepted'; exit 1
fi
if AMHH_DEMO_ORIGIN=http://localhost:18443 python -m django check > "$work/invalid.log" 2>&1; then
  echo 'Insecure origin accepted'; exit 1
fi
echo 'DEMO_INVALID_CONFIG_REFUSED_PASS'
python -m django migrate --noinput
python -m spike.demo_seed seed > "$work/accounts.json"
# Real separate WSGI server, loopback only.
gunicorn spike.demo_wsgi:application --bind 127.0.0.1:18081 --workers 2 --timeout 30 --access-logfile /dev/null > "$work/app.log" 2>&1 &
app_pid=$!
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=localhost' -addext 'subjectAltName=DNS:localhost' -keyout "$work/key.pem" -out "$work/cert.pem" > /dev/null 2>&1
image="caddy@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0"
docker pull "$image"
printf 'DEMO_PROXY_IMAGE %s\n' "$image"
export DEMO_GATE_HASH="$(docker run --rm "$image" caddy hash-password --plaintext "$gate_password")"
# Caddy is the only proxy; localhost TLS certificate trusted explicitly by curl.
docker run -d --name "$proxy" --network host --env DEMO_HOST --env DEMO_PORT --env DEMO_BIND --env DEMO_GATE_USER --env DEMO_GATE_HASH --env AMHH_PROXY_TOKEN -v "$PWD/ops/demo/Caddyfile:/etc/caddy/Caddyfile:ro" -v "$work/cert.pem:/certs/cert.pem:ro" -v "$work/key.pem:/certs/key.pem:ro" "$image" >/dev/null
base="$AMHH_DEMO_ORIGIN"
for i in $(seq 1 30); do
  code="$(curl -s --cacert "$work/cert.pem" -o /dev/null -w '%{http_code}' "$base/login/" || true)"
  [[ "$code" == 401 ]] && break
  sleep 1
done
[[ "$code" == 401 ]]
[[ "$(curl -s --cacert "$work/cert.pem" -u 'reviewer:wrong-password' -o /dev/null -w '%{http_code}' "$base/login/")" == 401 ]]
auth="$DEMO_GATE_USER:$gate_password"
request() { curl --silent --show-error --cacert "$work/cert.pem" -u "$auth" "$@"; }
[[ "$(request -o /dev/null -w '%{http_code}' "$base/")" == 404 ]]
[[ "$(curl -s -o /dev/null -w '%{http_code}' -H 'Host: localhost' -H 'X-Forwarded-Proto: https' http://127.0.0.1:18081/login/)" == 403 ]]
[[ "$(request -o /dev/null -w '%{http_code}' -H 'X-AMHH-Proxy: forged' "$base/login/")" == 200 ]]
request -D "$work/headers" -c "$work/cookies" -o "$work/login.html" "$base/login/?role=demo_rep"
grep -q 'value="demo_rep"' "$work/login.html"
grep -qi '^cache-control: no-store' "$work/headers"
grep -qi '^x-frame-options: DENY' "$work/headers"
grep -qi '^strict-transport-security:' "$work/headers"
grep -qi '^set-cookie: csrftoken=.*Secure' "$work/headers"
csrf="$(awk '$6=="csrftoken" {print $7}' "$work/cookies")"
[[ -n "$csrf" ]]
password="$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["password"])' "$work/accounts.json")"
login() {
  request -b "$work/cookies" -c "$work/cookies" -D "$work/post-headers" -o /dev/null -w '%{http_code}' -H "Origin: $base" --data-urlencode "csrfmiddlewaretoken=$csrf" --data-urlencode "username=$1" --data-urlencode "password=$password" "$base/login/"
}
# Hostile origin rejected even with the correct CSRF token and demo credentials.
[[ "$(request -b "$work/cookies" -o /dev/null -w '%{http_code}' -H 'Origin: https://invalid.example' --data-urlencode "csrfmiddlewaretoken=$csrf" --data-urlencode 'username=demo_rep' --data-urlencode "password=$password" "$base/login/")" == 403 ]]
[[ "$(login demo_rep)" == 302 ]]
grep -qi '^set-cookie: sessionid=.*Secure' "$work/post-headers"
[[ "$(request -b "$work/cookies" -o /dev/null -w '%{http_code}' "$base/membership/")" == 200 ]]
[[ "$(request -b "$work/cookies" -o /dev/null -w '%{http_code}' "$base/operations/")" == 404 ]]
csrf="$(awk '$6=="csrftoken" {print $7}' "$work/cookies")"
[[ "$(request -b "$work/cookies" -c "$work/cookies" -o /dev/null -w '%{http_code}' -H "Origin: $base" --data-urlencode "csrfmiddlewaretoken=$csrf" "$base/logout/")" == 302 ]]
[[ "$(request -b "$work/cookies" -o /dev/null -w '%{http_code}' "$base/membership/")" == 404 ]]
request -b "$work/cookies" -c "$work/cookies" -o "$work/login.html" "$base/login/?role=demo_admin"
csrf="$(awk '$6=="csrftoken" {print $7}' "$work/cookies")"
[[ "$(login demo_admin)" == 302 ]]
[[ "$(request -b "$work/cookies" -o /dev/null -w '%{http_code}' "$base/operations/")" == 200 ]]
echo 'DEMO_HTTPS_PERIMETER_PASS auth=401 direct=403 csrf=403 role_switch=rep_to_admin tls=verified'
