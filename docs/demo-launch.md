# DEMO-05 — disposable loopback launcher
This is a reproducible local/remote-host candidate, not an already deployed URL. The foreground command creates a new isolated PostgreSQL container and database, dedicated non-superuser application role, fresh credentials, Gunicorn, worker and pinned Caddy proxy. Only ports 15432 (PostgreSQL), 18081 (app) and 18443 (HTTPS) on loopback; refuses occupied ports and refuses root. Uses existing local Docker installation and a Python 3.13 environment on Linux. Explicit SSH/TCP Docker endpoints are refused before any mutation; a Unix socket still must be operated on the designated host, not forwarded to a remote daemon. It never uses an existing database or exposes a public port. All data synthetic; no external provider calls. No persistent host service or automatic restarts: if a child dies, the foreground supervisor stops. Maximum lifetime 8h. On ordinary exit/INT/TERM containers, anonymous data volumes, local logs and credentials are removed. Power loss/SIGKILL may leave resources; use docker ps -a with exact amhh-demo-* name and confirm ownership before removing manually. Do not use global prune. Docker group is privileged; use a dedicated isolated host/VM. No use of production hosts without explicit host approval.

Prerequisites: Docker, Python 3.13 venv, curl, openssl, trusted certificate/key for a selected private hostname, CA bundle, three free loopback ports. From exact checked-out branch:
```sh
python3.13 -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock -r requirements.demo.txt
export AMHH_DEMO=synthetic-only
export DEMO_HOST=localhost
# Supply actual absolute paths; for local-only test create a trusted local certificate.
export DEMO_CERT=/absolute/path/cert.pem DEMO_KEY=/absolute/path/key.pem DEMO_CA=/absolute/path/ca.pem
bash ops/demo/launch.sh
```
The command prints the local URL and temporary credentials directory only after a TLS and health check. Read gate.txt and accounts.json locally, not in public CI or chat. Visit https://localhost:18443/login/ using a browser that trusts the certificate. Stop with Ctrl-C. A new start seeds a fresh DB and generates new credentials. No host reset/delete endpoint.
For phone access, the next step requires a selected dedicated server and a private authenticated network or tunnel with trusted DNS/certificate and explicit exposure review. The loopback launcher deliberately does not install a tunnel, provision an external certificate or firewall, or publish a public URL. Use no real personal data. CI test uses locally generated short-lived certificate, role login/denial, file permissions, refusal of a remote Docker endpoint, and ordinary cleanup. Image advisory/provenance audit and remote host verification remain launch gates.