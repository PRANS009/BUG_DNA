# Deployment Guide

## Local Development (Apple Silicon M1 / macOS / Linux)

1. Backend:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r backend/requirements.txt -r backend/requirements-dev.txt
   cd backend
   alembic upgrade head
   uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```
2. Frontend:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```

## Docker Compose Deployment

```bash
export AUTH_SECRET_KEY="$(openssl rand -hex 32)"
docker compose up --build -d
```

- Frontend: `http://127.0.0.1:3000`
- Backend API: `http://127.0.0.1:8000`
- PostgreSQL persists in the `bugdna_pgdata` volume.

## Database Migrations & Backup

Run migrations inside the backend container or local venv:
```bash
cd backend && alembic upgrade head
```
Back up PostgreSQL with `pg_dump`:
```bash
docker compose exec postgres pg_dump -U bugdna bugdna > bugdna_backup.sql
```

## Low-Cost Hosting Notes

- **Frontend**: Deploy `frontend/` to Vercel with `NEXT_PUBLIC_BACKEND_URL` pointing to your HTTPS FastAPI origin.
- **Backend + PostgreSQL**: Deploy `backend/Dockerfile` to Render, Fly.io, or Railway alongside managed PostgreSQL. Set `APP_ENV=production`, a 32+ byte `AUTH_SECRET_KEY`, and explicit `CORS_ORIGINS`.

## Password Reset Email Delivery (`backend/.env`)

Create `backend/.env` (gitignored) from `backend/.env.example` and configure SMTP before restarting the backend:

```ini
MAIL_MODE=smtp
SMTP_HOST=smtp.your-provider.com
SMTP_PORT=587
SMTP_USE_TLS=true
SMTP_USERNAME=your-smtp-username
SMTP_PASSWORD=your-smtp-app-password
SMTP_FROM_EMAIL=noreply@your-domain.com
FRONTEND_ORIGIN=http://127.0.0.1:3000
```

- For port `587`, set `SMTP_USE_TLS=true` (STARTTLS). For port `465`, set `SMTP_USE_TLS=true` (implicit TLS/SSL).
- `FRONTEND_ORIGIN` controls the host in reset links (`https://your-domain.com` in production; a `127.0.0.1` link only works on the same machine).
- Restart `uvicorn` (or `docker compose up -d --force-recreate backend`) after updating `backend/.env`.

## GitHub App Onboarding (`backend/.env`)

To enable the one-click **Connect with GitHub** flow on `/github`:

1. Create a GitHub App under **GitHub → Settings → Developer settings → GitHub Apps → New GitHub App**:
   - **Homepage URL**: `http://127.0.0.1:3000` (localhost) or `https://your-domain.com` (production)
   - **Callback URL**: `http://127.0.0.1:8000/api/v1/github/oauth/callback` (localhost) or `https://api.your-domain.com/api/v1/github/oauth/callback` (production)
   - **Setup URL**: `http://127.0.0.1:3000/github` (localhost) or `https://your-domain.com/github` (production) — returns users automatically to PR Guardian after granting repository access
   - **Expire user authorization tokens**: recommended (default)
   - **Request user authorization (OAuth) during installation**: enabled
   - **Webhook**: optional/unchecked unless using webhook delivery (`GITHUB_WEBHOOK_SECRET` is configured independently)
   - **Repository permissions (read-only)**:
     - **Contents**: Read-only
     - **Metadata**: Read-only
     - **Pull requests**: Read-only
   - **Account permissions (read-only)**:
     - **Email addresses**: Read-only (used for GitHub sign-up / email matching)
2. Generate a Client Secret in the GitHub App settings and add these variables to `backend/.env`:

```ini
GITHUB_APP_SLUG=your-github-app-slug
GITHUB_APP_CLIENT_ID=Iv1.xxxxxxxxxxxxxxxx
GITHUB_APP_CLIENT_SECRET=your_github_app_client_secret
GITHUB_APP_REDIRECT_URI=http://127.0.0.1:8000/api/v1/github/oauth/callback
```

3. Restart the backend (`cd backend && ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`, or `docker compose up -d --force-recreate backend`).
   - If these variables are omitted, `/github` automatically falls back to **Advanced** (manual fine-grained personal access token).

## Public Multi-User Deployment Checklist

1. **Provision PostgreSQL** (managed PostgreSQL or Docker `postgres:16-alpine` with `bugdna_pgdata` volume) so accounts, projects, scans, findings, and GitHub OAuth links persist across restarts.
2. **Configure Backend Environment Variables**:
   - `APP_ENV=production`
   - `DEBUG=false`
   - `DATABASE_URL=postgresql+psycopg2://USER:PASSWORD@HOST:5432/bugdna`
   - `AUTH_SECRET_KEY=<32+ char random secret>`
   - `BACKEND_ORIGIN=https://api.your-domain.com` (automatically derives `GITHUB_APP_REDIRECT_URI` if omitted)
   - `FRONTEND_ORIGIN=https://your-domain.com` (automatically added to `CORS_ORIGINS` and used for OAuth redirects + password-reset links)
   - `GITHUB_APP_SLUG=<your-github-app-slug>`
   - `GITHUB_APP_CLIENT_ID=<Iv1.xxxxxxxx>`
   - `GITHUB_APP_CLIENT_SECRET=<your-client-secret>`
   - `GITHUB_APP_REDIRECT_URI=https://api.your-domain.com/api/v1/github/oauth/callback`
   - Optional SMTP for password resets: `MAIL_MODE=smtp`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS=true`
3. **Run Database Migrations**:
   ```bash
   cd backend && alembic upgrade head
   ```
4. **Configure Frontend Environment Variables** (build-time):
   - `NEXT_PUBLIC_BACKEND_URL=https://api.your-domain.com`
5. **Configure GitHub App Settings**:
   - **Homepage URL**: `https://your-domain.com`
   - **Callback URL**: `https://api.your-domain.com/api/v1/github/oauth/callback`
   - **Setup URL**: `https://your-domain.com/github`
   - **Request user authorization (OAuth) during installation**: Enabled
   - **Repository permissions**: `Contents: Read-only`, `Metadata: Read-only`, `Pull requests: Read-only`
   - **Account permissions**: `Email addresses: Read-only`
6. **Build & Start**:
   ```bash
   docker compose up --build -d
   ```

## Google Sign-In Setup (Optional)

1. In **Google Cloud Console → APIs & Services → Credentials → Create Credentials → OAuth client ID** (Web application):
   - **Authorized JavaScript origins**:
     - Localhost: `http://localhost:3000` and `http://127.0.0.1:3000`
     - Production: `https://your-domain.com`
2. Set the same Google Client ID in both services:
   - Backend (`backend/.env`): `GOOGLE_CLIENT_ID=<your-client-id>.apps.googleusercontent.com`
   - Frontend (`frontend/.env.local` or build arg): `NEXT_PUBLIC_GOOGLE_CLIENT_ID=<your-client-id>.apps.googleusercontent.com`
3. Restart backend and rebuild/restart frontend:
   ```bash
   cd backend && ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   cd frontend && npm run build && npm run start -- -p 3000 -H 127.0.0.1
   ```
