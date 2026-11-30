# Deployment and recovery

The Compose package is a loopback staging configuration for the web UI, account storage and PostgreSQL. Production mode disables host-path scanning. Hosted scanning still needs an owned, isolated snapshot ingestion service. Keep trusted local scanning in the single-user development configuration described in the README.

## Staging package

Create a private root .env with a random URL-safe POSTGRES_PASSWORD and a separate random AUTH_SECRET_KEY of at least 32 characters. Generate each separately with `python3 -c 'import secrets; print(secrets.token_urlsafe(48))'`. Retain the signing key across restarts.

```sh
docker compose config --quiet
docker compose up --build -d
docker compose ps
curl --fail http://127.0.0.1:8000/health
```

The backend waits for PostgreSQL readiness and applies Alembic migrations before serving. The database volume persists across ordinary restarts. Container runtime builds and live PostgreSQL acceptance still require verification. The Actions workflow builds and tests on push and pull request. Deployment requires a separate operator action.

For separate hosting, build the frontend from frontend/ with NEXT_PUBLIC_BACKEND_URL set to the HTTPS API origin. The App Router project can use a Next-compatible host. Run the backend container with APP_ENV=production, a managed PostgreSQL DATABASE_URL, AUTH_SECRET_KEY and CORS_ORIGINS containing only the frontend HTTPS origin. Provide TLS termination and ingress request limits. Use one worker on a small host. In-process proposals, history caches and admission limits are process-specific. Verify memory under representative scans before sharing the service.

## Database recovery

Use a restricted backup destination because backups contain private project metadata and credential material. Back up before migrations. Keep encryption and authentication settings separately in protected storage.

```sh
docker compose exec -T db pg_dump -U bugdna -d bugdna -Fc > bugdna-backup.dump
```

Restore into a newly provisioned, empty recovery database with matching PostgreSQL tools, then check schema revision and signed-in project access before switching traffic.

```sh
pg_restore --exit-on-error --no-owner --dbname="$RECOVERY_DATABASE_URL" bugdna-backup.dump
(cd backend && DATABASE_URL="$RECOVERY_DATABASE_URL" ../.venv/bin/python -m alembic current)
```

## Optional local test runner

Build the dedicated runner image on an authorized Docker host with `docker build -t bugdna-test-runner:local runner`. The trusted local backend needs Docker CLI access. Set TEST_RUNNER_MODE=docker only on a dedicated test host. Project dependencies and non-Python assets are omitted from the bounded snapshot. The runner never installs project dependencies. The staging backend container has no Docker socket.
