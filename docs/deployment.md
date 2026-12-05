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
