# BugDNA AI

Understand Your Bugs. Discover Their DNA.

A Python code intelligence platform. The FastAPI backend and Next.js App Router frontend run independently. The foundation requires Python 3.11+ and Node 20.9+. On an 8 GB Mac run one backend worker. The frontend build uses one worker.

## Local setup

From the project directory on macOS or Linux:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r backend/requirements-dev.txt
cd backend
cp .env.example .env
python -m app
```

From a second terminal in the project directory:

```sh
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

Open http://localhost:3000. The public backend URL is set at frontend build time. The backend reads its environment file from its working directory. Interactive API documentation is at http://127.0.0.1:8000/docs.

## Quick scan vs. saved project scan

- **Scan a project (Saved Project Scan)**: Available from the [Dashboard](http://127.0.0.1:3000/dashboard) and inside each project page (`/projects/<id>`). Requires signing in and selecting an owned project. Results are persisted to the database, deduplicated via BugDNA fingerprints, listed in **Recent Scan Sessions**, and compared against previous scans in **Changes since previous scan**.
- **Quick local scan**: Available at `/scanner` (or via the secondary **Quick local scan** link). Runs an immediate AST + static-analysis scan on an authorized local workspace path (`SCANNER_AUTHORIZED_ROOTS`) without requiring a project record. **Quick scan results aren’t added to your dashboard history.**

## Password recovery & email configuration

- Local development uses `MAIL_MODE=disabled` (logs operational warning) or `MAIL_MODE=capture` (in-memory test mailbox).
- Production requires `MAIL_MODE=smtp` with `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, and `FRONTEND_ORIGIN` using `https://`.

## Verification

```sh
curl --fail http://127.0.0.1:8000/health
(cd backend && ../.venv/bin/python -m pytest -v)
(cd frontend && npm run build && npm run typecheck)
```

The liveness endpoint returns `{"status":"ok"}` and requires no external services.

## Python scanner

Configure an explicitly authorized **canonical absolute** workspace path in backend/.env, using JSON array syntax. Create a dedicated directory for projects and inspect trusted local source only. Example setting:

    SCANNER_AUTHORIZED_ROOTS=["/absolute/workspace"]

Restart the backend after settings changes. Use an existing directory beneath that workspace.

```sh
curl --fail http://127.0.0.1:8000/api/v1/scanner/health
curl --fail -X POST http://127.0.0.1:8000/api/v1/scanner/scan \
  -H 'Content-Type: application/json' \
  -d '{"project_path":"/absolute/workspace/my-project"}'
# Substitute the scan_id returned by the POST.
curl --fail "http://127.0.0.1:8000/api/v1/scanner/scan/$SCAN_ID"
```

The response includes the UUID, UTC timestamps, duration, scanner version, applied limits, summary, per-file records and errors. An empty authorized directory returns the following fields (excerpt):

```json
{"status":"completed","complete":true,"files":[],"errors":[]}
```

Local scanning reads each regular Python file through a pinned parent descriptor. Syntax errors are recorded per file. The engine never imports the project or installs its dependencies. The scanner requires POSIX descriptor operations available on macOS and Linux. Keep the service on loopback. Production mode disables filesystem-path submissions. AST metadata can contain private names and expressions.

The default budgets are 1 MiB per file, 5,000 files, 120 seconds, one simultaneous scan and a 2 MiB serialized report. Limits also apply to directory depth (64) and AST nodes (20,000 per file). Expression previews truncate at 512 characters. A deadline is cooperative between directory entries and files. An individual parse occurs in-process and can exceed the deadline. Use an isolated, read-only snapshot and process-level resource limits before accepting untrusted uploaded repositories. Scans of a live working tree do not provide atomic repository snapshots.

Virtual environments, conventional build and tool caches, links and special files are excluded. Set SCANNER_EXTRA_EXCLUSIONS to a JSON array of directory basenames. Symlink following is unsupported. Only the configured workspace owner should be able to create hard links or mounts there.

A single process retains at most 20 serialized reports for one hour. Expired entries are pruned on access. Restarting loses them and multiple worker processes do not share them. See [architecture](docs/architecture.md) and [API reference](docs/api.md).

## Findings and assistance

Scans also run isolated Ruff checks and custom AST rules. Each finding has an occurrence ID, exact BugDNA fingerprint, similarity group and historical state. A complete rescan can mark an absent pattern resolved. A partial scan preserves earlier open findings. Read the [API examples](docs/api.md) for deterministic explanations and local assistance.

AI is disabled by default. To use an existing local Ollama service, set AI_ENABLED=true and AI_MODEL to an installed compatible model tag in backend/.env. The default tag is qwen2.5-coder:1.5b. No model is downloaded by the application. If generation fails, the response still contains the deterministic evidence. See backend/.env.example for the model context, timeout and output limits.

For a reproducible HTTP adapter check, run `.venv/bin/python scripts/check_ollama_transport.py` from the project root. This starts an ephemeral local test server with synthetic responses. Current phase-by-phase acceptance evidence and outstanding work are in [PHASE_STATUS.md](PHASE_STATUS.md).

## Local pull request review

BugDNA can compare exact Git revisions locally without checking out either revision or changing a dirty worktree. The CLI and the GitHub Actions workflow use the same scanner, rules, fingerprints and coverage-aware comparison engine. No AI, database, GitHub credential or installation of the reviewed project's dependencies is needed.

Install the CLI from the repository root after creating the normal environment:

```sh
python -m pip install -r backend/requirements-dev.txt
python -m pip install ./backend
bugdna review --repo . --base origin/main --head HEAD --format markdown
```

`--base` is the target branch/revision; BugDNA finds its merge base with `--head`. Use the exact PR head SHA for a review. Formats are `text`, `markdown` and versioned `json`; `--json-output report.json` writes full evidence alongside another output format. Exit codes: `0` complete review, `1` partial review (report still produced; inspect coverage), and `2` rejected request such as an unavailable revision or invalid configuration.

### Recreate the order-processing demo

This makes a disposable local Git repository. It never overwrites a non-empty destination:

```sh
DEMO_DIR="$(mktemp -d)"
rmdir "$DEMO_DIR"
python scripts/create_pr_demo.py "$DEMO_DIR"
bugdna review --repo "$DEMO_DIR" --base main --head demo/pr-before-fix --format markdown
bugdna review --repo "$DEMO_DIR" --base main --head feature/order-discount \
  --previous-head demo/pr-before-fix --format markdown
bugdna review --repo "$DEMO_DIR" --base main --head demo/incomplete --format markdown
```

The first report identifies one new mutable-default finding. The follow-up compares the PR base and the prior PR head separately: the finding remains absent versus base and is explicitly **fixed since previous review**. The incomplete branch retains that earlier finding as **Needs review** because `legacy.py` could not be parsed, while still identifying the separate new finding in `orders.py`. The final command intentionally exits `1` for partial coverage. The fixture script prints all revisions and can recreate these reports deterministically.

The JSON report also records changed paths and Git-detected renames. A renamed file preserves a finding match only when fingerprint and symbol context match one-to-one; ambiguous occurrences remain Needs review. A documentation-only change returns `no_applicable_files`, distinct from a failed or partial Python analysis.

### GitHub Actions review

The reusable composite action lives at [`.github/actions/review`](.github/actions/review/action.yml). [The example workflow](docs/examples/bugdna-review.yml) pins it to the published implementation commit `6b2e657920b8278468856e8194bd1f8c45066f96`. The action runs the same local CLI and scanner against exact target/head SHAs, finds the merge base, and optionally compares the previous PR head. It does not install or execute PR project dependencies or tests. The job summary and 14-day JSON artifact work with read-only `contents` and `pull-requests` permissions.

For a persistent same-repository comment, also install [the publisher workflow](.github/workflows/bugdna-comment.yml) and both trusted helpers ([comment renderer](.github/scripts/publish_pr_comment.cjs), [report ingester](.github/scripts/ingest_ci_report.cjs)) on the client's default branch. The publisher uses a separate `workflow_run` job, checks the current PR head before writing, and updates only a comment authored by `github-actions[bot]` with BugDNA's marker. It skips fork PRs, which retain the read-only summary and artifact. Its job needs `actions: read`, `issues: write` and `pull-requests: write`; the analysis job remains read-only. This workflow has not been executed against a live GitHub repository from this checkout.

GitHub-hosted runner minutes, artifact retention and API rate limits depend on the repository's GitHub plan and usage. The two workflows and publisher code are prepared for an authorized pilot, but enabling them in a client repository and publishing a comment are external actions that have not occurred.

### Persist CI reviews in the web app

For shared review history, first apply migrations and set the project **GitHub repository URL** to the same `owner/repository` reported by the Action. On the project page choose **Create or rotate CI token**, then save the returned value as the client repository secret `BUGDNA_INGEST_TOKEN`. Set the repository variable `BUGDNA_API_URL` to the reachable HTTPS base URL for this BugDNA backend. The separate trusted `workflow_run` publisher receives these settings only after it verifies the report and publishes the marked PR comment; the analysis job never receives the project token. Upload failures are reported separately and do not erase the local Actions summary, artifact or comment. Do not use `127.0.0.1` as the API URL for GitHub-hosted runners; they cannot reach a developer's laptop.

The token is project-scoped and its hash is stored by the backend. The upload is capped at 2 MiB, validates repository identity and report schema, and is idempotent for a pull request head and analyzer configuration. The project page lists stored PR summaries and opens the saved report. CI credentials can be revoked from the same page. Reports contain revisions, finding locations and bounded analyzer evidence, not full source files. This optional upload sends that report to the backend you configured; local CLI use does not.

Apply the schema migration before enabling CI ingestion on an existing persistent database:

```sh
cd backend
../.venv/bin/python -m alembic upgrade head
```

## Project workflow

Register, open **Projects**, create a project with an authorized local path, select its name and choose **Scan project**. The project page shows persisted scans and paginated findings. Refresh the page or restart the backend to revisit history. The standalone **Code Scanner** uses temporary reports and offers local AI assistance, patch review and regression-test proposals for individual findings. Use a private writable copy when exercising patch workflows.

Project and account records use SQLite in local development. Configure a persistent private `AUTH_SECRET_KEY` in backend/.env to retain logins across restarts. Without one the development process generates a temporary signing key. The release configuration requires an explicit key. Sign-out revokes the current token in the database.

Dashboard metrics cover projects owned by the signed-in user. File counts use the latest scan per project. Open findings count tracked fingerprints. The health score deducts 15 points for each critical, 8 per high, 3 per medium and 1 per low open fingerprint from 100, with a floor of zero. Partial coverage can miss issues. The UI displays “Awaiting scan” before the first scan.

## Compare scans and triage

Apply the database migration before using scan history comparison or triage. From the repository root, after creating `.venv` and installing requirements:

```sh
cd backend
cp .env.example .env  # only needed for a new local setup
../.venv/bin/python -m alembic upgrade head
```

Start the backend and frontend in separate terminals (from the repository root):

```sh
cd backend && ../.venv/bin/python -m app
```

```sh
cd frontend && npm run dev
```

Open http://127.0.0.1:3000, sign in, open a project, and run a scan. Change Python code and run another scan. On the project details page, choose **Compare scans**. The comparison defaults to the latest usable scan and its closest earlier scan. Use the selectors to compare another pair. Select a state count to filter; use severity and file filters to narrow the paginated findings. Open a row to review both source locations, evidence and why it matched or needs review. Set Open, Investigating, Accepted risk or False positive, add an optional note and save. Triage is stored separately from scan status and appears again after reloading the page.

For a repeatable real-scanner workflow demonstration, run this from the repository root:

```sh
(cd backend && ../.venv/bin/python -m pytest -q tests/test_scan_comparison_triage.py::test_two_scan_workflow_and_triage_survive_reload)
```

The test creates an isolated two-file Python project, runs the authenticated persistent scan API twice, moves a mutable-default finding down several lines, fixes a bare-except finding, introduces a dynamic-evaluation finding, and makes the file containing a shell-enabled subprocess call unparseable. The expected actual comparison counts are **1 New, 1 Still present, 1 Resolved, and 1 Needs review**. It then marks the persistent finding Investigating and confirms the status and note survive a new application client using the same database.

The comparison endpoint is `GET /api/v1/projects/{project_id}/comparison`; it accepts baseline/current scan IDs, state, severity, path, limit and offset. Summary counts describe the full unfiltered comparison and are calculated before pagination. Triage is available at `GET /api/v1/findings/{finding_id}/triage` and `PATCH /api/v1/findings/{finding_id}/triage`. Ambiguous duplicate occurrences cannot receive or inherit a triage decision. Comparisons involving older scan rows without stored analyzer coverage metadata return Needs review when coverage is needed to infer New or Resolved.

## Local verification

```sh
(cd backend && ../.venv/bin/python -m ruff check app tests)
(cd backend && ../.venv/bin/python -m pytest -q --cov=app --cov-report=xml)
(cd frontend && npm ci && npm test && npm run build && npm run typecheck)
.venv/bin/python scripts/smoke.py
```

The browser workflow requires free loopback ports 3000 and 8000, a frontend built with the default backend URL, Python Playwright and its Chromium installation. It registers a temporary account in an isolated database, scans a fixture repository through the UI and checks the saved finding after reload.

```sh
.venv/bin/python -m pip install playwright
.venv/bin/python -m playwright install chromium
.venv/bin/python scripts/browser_workflow.py
```

See [deployment and recovery](docs/deployment.md), [security boundaries](docs/security.md), [troubleshooting](docs/troubleshooting.md) and [release status](PHASE_STATUS.md) before sharing an instance.
