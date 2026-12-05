# Troubleshooting Guide

- **`401 Authentication required` on `/api/v1/projects` or `/api/v1/dashboard/summary`**: Sign in via `/login` or `POST /api/v1/auth/login` and send `Authorization: Bearer <token>`.
- **`403 Local filesystem scans are disabled`**: Local path scanning is disabled when `APP_ENV=production`. Use `APP_ENV=development` for trusted-local scans with `SCANNER_AUTHORIZED_ROOTS` configured.
- **`409 Stale patch rejected`**: The target source file changed after the fix proposal was generated. Re-scan and generate a fresh fix proposal.
- **`unavailable` status on regression test execution**: `TEST_RUNNER_MODE` defaults to `disabled` so untrusted code never runs on the host. Enable `TEST_RUNNER_MODE=docker` only on an isolated container host.
- **Frontend `tsc` duplicate `.next/types` error**: Run `rm -rf frontend/.next` before `npm run typecheck`.
