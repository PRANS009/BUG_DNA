# BugDNA AI development status

Repository inspection found completed foundations through AI assistance. Local git metadata is not present. Existing code was retained and extended.

| Phase | Status |
| --- | --- |
| 1 · Project foundation | Completed |
| 2 · AST scanner | Completed |
| 3 · Detection engine | Completed |
| 4 · Fingerprinting | Completed |
| 5 · Root cause | Completed |
| 6 · Optional AI | Verification pending |
| 7 · Fix generation | Completed |
| 8 · Regression tests | Verification pending |
| 9 · Dependency analysis | Completed |
| 10 · Persistence | Verification pending |
| 11 · Frontend dashboard | Verification pending |
| 12 · System integration | Verification pending |
| 13 · GitHub PR Guardian | Verification pending |
| 14 · Security and quality | Verification pending |
| 15 · Deployment and documentation | Verification pending |

## Scan comparison and triage delivery

Status: Completed and verified as a focused workflow enhancement to persistent scan history (this does not mark later roadmap phases complete).

- Added persisted analyzer-configuration snapshots and a deterministic SHA-256 source revision for new saved scans.
- Added a project-owned comparison endpoint with selectable same-project scans, one-to-one fingerprint/symbol matching, coverage-aware New/Still present/Resolved/Needs review decisions, explanations, filters, pagination, and unfiltered summary counts.
- Partial or failed file coverage, disabled rules, changed analyzer configuration, missing historical metadata, and duplicate fingerprints avoid unsupported resolution/novelty claims.
- Added current triage state and append-only triage history with actor, previous status, note and timestamp. Triage writes enforce project ownership and reject ambiguous occurrences.
- Added comparison controls, counts, filters, location/evidence detail and triage history to the existing project details page.
- Added migration `9c4e7a2b1d30`; made the existing revocation migration tolerant of local databases where `create_all` had already created its table.
- Added an API-driven two-scan test covering moved lines, corrected finding, new finding, parse-failure coverage, triage persistence, duplicate identities, legacy metadata and cross-project access.

Verification on 2026-11-30:

- `cd backend && ../.venv/bin/python -m alembic upgrade head`: passed against the existing local SQLite database (which had a pre-created revocation table).
- Fresh SQLite upgrade and Alembic schema check passed; upgrade/check also passed for a database whose tables were pre-created by the current ORM before its version row advanced.
- `cd backend && ../.venv/bin/python -m pytest -q`: 97 passed, 0 failed; one Starlette/httpx deprecation warning.
- `cd backend && ../.venv/bin/ruff check app tests`: passed.
- `cd frontend && npm run typecheck && npm test && npm run build`: typecheck passed, 3 frontend tests passed, production build succeeded.
- Two-scan API demo: 1 New, 1 Still present, 1 Resolved, 1 Needs review; the moved finding line was matched and triage survived a new client/database session.
- Local UI and API processes were responsive at `http://127.0.0.1:3000` and `http://127.0.0.1:8000/health` during verification.

## Current verification

- Backend suite, including original regressions, security tests and comparison/triage tests: 97 passed, zero failed, one Starlette HTTPX deprecation warning. Focused Ruff checks pass. Measured statement coverage of 89 percent is from the prior baseline run.
- Frontend API client: 3 Node tests passed. Production build and TypeScript checks pass.
- Alembic initial schema and revocation migration upgraded, checked against metadata, downgraded and upgraded again on temporary SQLite. PostgreSQL migration SQL generation passes.
- Docker Compose configuration validation passes. A 100-file synthetic AST scan completed in 1.24 seconds with all files parsed.
- Frontend browser automation is available as scripts/browser_workflow.py and is configured in CI. It could not run locally because Playwright is not installed. Package installation was blocked by offline package metadata and the user's npm cache permissions.
- Local live-server smoke checks returned frontend HTTP 200 and backend health HTTP 200; OpenAPI exposed the comparison and triage routes. No live PostgreSQL server, Docker daemon, or Ollama executable is available. No deployment or real GitHub API integration was performed.

## Changes in this completion pass

- Fixed PR analysis to use the actual scanner rule engine. Bound previews and approvals to the authenticated repository connection. Parse failures are returned as errors. Dry-run approval reports comments_published=false. Webhook requests require configured HMAC verification, cap payload size, and tolerate concurrent duplicate delivery.
- Fixed source patch reads and writes to use authorized directory descriptors, reject non-UTF-8 edits, bind proposals to the scan's source revision, and refuse to overwrite intervening edits during rollback.
- Reworked regression-test snapshots to include only bounded regular Python files, skip links and hidden secrets, and execute in a read-only, unprivileged, network-disabled container with bounded resources and no host mount. Added a runner image definition.
- Made account logout revoke the selected JWT, constrained bcrypt input size, require a private explicit production signing key, and avoid database initialization on liveness checks.
- Made persisted scan fingerprint reconciliation occurrence-aware, preserve ambiguous repeated findings, persist root-cause reports and expose owner-checked finding details and explanations.
- Added project history and finding pages, responsive mobile navigation, empty dashboard health state, API client tests, browser workflow, Docker packaging, Compose, CI, and security/deployment/troubleshooting documentation.
- Added scan comparison and developer triage with coverage-aware historical outcomes, persistent review notes, migration support and a two-scan acceptance demo.

## Remaining limitations and release gates

- Real PostgreSQL service behavior and live Docker runner execution need a host with those services. Runner image construction is defined and CI builds it.
- Actual Ollama generation and remote GitHub repository fetch/comment publication are not configured. PR analysis accepts authorized repository plus caller-supplied changed files. Publishing remains dry-run only.
- No hosted safe snapshot ingestion service or hard process isolation for AST parsing exists. The trusted local path interface is disabled in production.
- Durable approval history, persistent standalone proposals, GitHub OAuth/app flow, full interactive PR page, AI provider status UI, charts, and end-to-end browser execution still need implementation or verification.
- Docker application and CI workflow builds are configuration checked but not executed locally due to the absent Docker daemon. No deployment occurred.
