# Local API

FastAPI publishes the typed schema at /openapi.json and the interactive reference at /docs. The version prefix defaults to /api/v1.

| Method | Path | Result |
| --- | --- | --- |
| GET | /health | Process liveness |
| GET | /api/v1/scanner/health | Python AST engine identity |
| POST | /api/v1/scanner/scan | Scan a configured local directory and return the full report |
| GET | /api/v1/scanner/scan/{scan_id} | Retrieve a retained report by UUID |
| GET | /api/v1/dashboard/findings | List deduplicated open BugDNA findings across owned projects (supports `severity`, `project_id`, `limit`, `offset`) |
| POST | /api/v1/auth/forgot-password | Request a password reset email (rate-limited, identical public response for known and unknown emails) |
| POST | /api/v1/auth/reset-password | Atomically consume a single-use reset token, update password, and invalidate prior sessions |

The scan body has one required field, project_path. Invalid path inputs return 400, denied access 403, missing inputs or expired reports 404, invalid schemas 422 and exhausted scanner capacity 429. File errors are included with a successful HTTP scan response. Inspect status and complete before using results.

### Findings and historical matching

Each file includes findings with rule IDs, severity, confidence, location, lexical context, occurrence UUID, fingerprint and group IDs. The history summary counts tracked patterns by current state. Reintroduced and recurring are properties of an occurrence. Ambiguous same-context duplicates stay independently navigable by occurrence UUID. The matcher does not guess a historical identity for them. History belongs to the normalized local project path within one process.

| Method | Path under /api/v1 | Body | Result |
| --- | --- | --- | --- |
| POST | /scanner/scan/{scan_id}/findings/{finding_id}/explain | Empty | Static evidence, conditional impact, related names and history |
| POST | /scanner/scan/{scan_id}/findings/{finding_id}/assist | JSON with optional question | Deterministic evidence plus optional model hypothesis |

Use the scan_id and occurrence_id from a scan that contains a finding. Both routes return 404 for an unknown pair.

```sh
BASE=http://127.0.0.1:8000/api/v1
curl --fail -X POST "$BASE/scanner/scan/$SCAN_ID/findings/$FINDING_ID/explain"
curl --fail -X POST "$BASE/scanner/scan/$SCAN_ID/findings/$FINDING_ID/assist" \
  -H 'Content-Type: application/json' -d '{"question":"What should I verify first?"}'
```

The assist response reports disabled, unavailable or generated. An available hypothesis is free text for review and has no authority to run commands, modify files or establish that a repair passed.

## Projects and saved scans

POST /api/v1/auth/register accepts email, full_name and password. POST /api/v1/auth/login accepts email and password. Use the returned access_token as a Bearer token on account, project, saved scan, dashboard and repository-connection requests. GET /api/v1/auth/me returns the caller. POST /api/v1/auth/logout revokes the presented token.

```sh
curl --fail http://127.0.0.1:8000/api/v1/projects \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"name":"Example","local_path":"/absolute/workspace/my-project"}'

curl --fail http://127.0.0.1:8000/api/v1/scans \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"project_id\":\"$PROJECT_ID\"}"

curl --fail "http://127.0.0.1:8000/api/v1/projects/$PROJECT_ID/scans" -H "Authorization: Bearer $TOKEN"
curl --fail "http://127.0.0.1:8000/api/v1/scans/$SCAN_ID/findings?offset=0&limit=25" -H "Authorization: Bearer $TOKEN"
```

## CI pull request review history

Run `alembic upgrade head` before enabling these endpoints on PostgreSQL. A project owner must set `repo_url` to the GitHub repository and create a project-scoped CI token:

```sh
curl --fail -X POST "$BASE/projects/$PROJECT_ID/ci-review-token" \
  -H "Authorization: Bearer $TOKEN"
```

The token is returned once; the database stores only its SHA-256 digest. Save it as a GitHub Actions secret, and set the repository variable `BUGDNA_API_URL` to the backend HTTPS base URL. The separate trusted `workflow_run` publisher uploads only after it confirms and publishes the current PR report; the untrusted analysis job never receives this credential. The report is limited to 2 MiB, must match the project's repository, and contains finding evidence and revision metadata rather than source files. Retrying the same PR/head/analyzer configuration returns the existing record.

| Method | Path | Authorization | Result |
| --- | --- | --- | --- |
| POST | /api/v1/reviews/ingest | Project CI bearer token | Ingest a validated versioned PR report; duplicate retries are idempotent |
| GET | /api/v1/projects/{project_id}/reviews?limit=20&offset=0 | Project owner session | Paginated summaries, newest first |
| GET | /api/v1/projects/{project_id}/reviews/{review_id} | Project owner session | Full stored versioned report |
| POST | /api/v1/projects/{project_id}/ci-review-token | Project owner session | Create/rotate a one-time token |
| DELETE | /api/v1/projects/{project_id}/ci-review-token | Project owner session | Revoke the project token |

The API rejects cross-project token use, mismatched repository reports, malformed schemas, non-JSON content and oversized payloads. CI ingestion is optional; local review and the Actions job summary/artifact remain usable without a BugDNA server.

Local patch generation uses POST /api/v1/scanner/scan/{scan_id}/findings/{finding_id}/fix. Read the proposed diff then POST its exact diff_hash to /api/v1/fixes/{fix_id}/approve. Applying and rolling back require separate POST requests to the apply and rollback subpaths. A 409 means the review state or source revision changed. Regression test generation uses the tests subpath on the same occurrence. Execution requires approval at /api/v1/tests/{test_id}/approve and an explicit request to /api/v1/tests/{test_id}/execute.

GitHub review accepts caller-supplied changed files for a locally registered repository. Webhook verification requires GITHUB_WEBHOOK_SECRET. A successful dry-run approval returns status approved_dry_run and comments_published=false. The running backend serves its precise route schemas at /openapi.json.

## Scan comparison and triage

Apply schema changes with `cd backend && ../.venv/bin/python -m alembic upgrade head`. Saved scans now include an optional source snapshot digest and analyzer configuration metadata. Existing scan rows remain readable; if their coverage metadata is absent, an unmatched finding is marked `needs_review` instead of being called new or resolved.

`GET /api/v1/projects/{project_id}/comparison` accepts `baseline_scan_id`, `current_scan_id`, optional `state` (`new`, `still_present`, `resolved`, `needs_review`), `severity`, `path`, `limit` and `offset`. Both scans must belong to the authorized project and baseline must predate current. If scan IDs are omitted, the endpoint selects the latest usable scan and its closest earlier usable scan. The summary counts cover the full comparison before pagination and filters. Each result includes both locations when matched, available evidence and a match/coverage explanation.

`GET /api/v1/findings/{finding_id}/triage` returns the current developer status and event history. `PATCH /api/v1/findings/{finding_id}/triage` accepts `{"status":"investigating","note":"Optional context"}`. Supported statuses are `open`, `investigating`, `accepted_risk` and `false_positive`. Ownership is verified through the finding's project. Ambiguous repeated occurrences return 409 and cannot inherit triage.

## GitHub App Onboarding & Remote PR Analysis

| Method | Path | Authorization | Result |
| --- | --- | --- | --- |
| GET | /api/v1/github/status | Public | Reports `webhook_configured`, `app_configured`, `app_slug`, `manage_access_url` |
| POST | /api/v1/github/oauth/start | User session | Creates single-use DB state bound to `user_id` and returns GitHub `authorize_url` |
| POST | /api/v1/github/oauth/start-auth | Public | Creates single-use DB state for GitHub sign-up/sign-in and returns `authorize_url` |
| POST | /api/v1/github/oauth/exchange | Public (one-time code) | Exchanges a single-use `github_exchange` code for a BugDNA JWT session + `next_path` |
| GET | /api/v1/github/oauth/callback | Single-use OAuth `state` | Exchanges code server-side, creates/signs in or links user, redirects to `/login` or `/github` |
| GET | /api/v1/github/account | User session | Returns `{connected, github_username, installation_id, manage_access_url}` |
| DELETE | /api/v1/github/account | User session | Disconnects the stored GitHub OAuth account for the caller |
| GET | /api/v1/github/app/repositories | User session | Lists repositories accessible to both the GitHub user and App installation |
| GET | /api/v1/github/repos/{owner}/{repo}/pulls | User session | Lists open PRs for an authorized repository |
| POST | /api/v1/github/pr/analyze-remote | User session | Fetches changed Python files for `{repo_full_name, pr_number}` and returns a preview review (`comments_published=false`) |
