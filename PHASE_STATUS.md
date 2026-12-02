# BugDNA AI pilot delivery status

Updated: 2026-12-02

Current delivery commit `6b2e657920b8278468856e8194bd1f8c45066f96` was pushed to `origin/main`. GitHub Actions run status could not be queried because the GitHub CLI is not installed; no live PR or comment publication was observed.

## Day 1 baseline

Repository was clean on `main` at `eb76988` before this implementation pass. The checkout already contained the FastAPI/Next.js application, AST scanner and rules, persisted scan comparison/triage, migrations, auth and API tests. The existing GitHub service did not fetch PR revisions: its analysis accepted caller-supplied changed-file contents, preview state was in memory, and publication returned `approved_dry_run`. No real GitHub PR publication path was present.

Observed baseline checks before changes:

- Backend `ruff check app tests`: passed.
- Backend `pytest -q`: 97 passed, one Starlette/httpx deprecation warning.
- Alembic current version: `9c4e7a2b1d30`; schema check found no pending operations.
- Frontend initially failed typecheck/build because stale duplicate generated `.next/types/* 2.ts` files were in the local generated directory. Removing those generated artifacts restored typecheck and production build; frontend tests passed (3).
- No Docker daemon, PostgreSQL service, Ollama executable, live GitHub test repository or credentials were available for live integration checks.

## Ordered delivery milestones

| Day | Milestone | Status | Evidence / blocker |
| --- | --- | --- | --- |
| 1 | Establish baseline | Completed | Baseline commands and pre-existing integration limits recorded above. |
| 2 | Reproducible order-processing Git demo | Completed | `scripts/create_pr_demo.py`; real fixture created at `/tmp/bugdna-pr-demo`. |
| 3 | PR comparison contract | Completed | `bugdna.pr-review.v1` includes repo, PR, target/base/head/previous SHAs, analyzer settings, coverage and counts. |
| 4 | Local Git revision analysis | Completed | Reads Git tree/blob objects; dirty worktree test confirms source/status unchanged. CLI installed and callable as `bugdna`. |
| 5 | Coverage and matching | Completed | Shared one-to-one comparator; moved lines and exact-context Git renames match; duplicate fingerprints, analyzer coverage, parse errors and docs-only changes have tests. |
| 6 | Reviewer output | Completed | Text, Markdown and JSON from same report; output escapes repository-controlled text and preserves full JSON evidence. |
| 7 | Local end-to-end demo | Completed | Initial report: 1 new, 3 pre-existing. Follow-up: 1 fixed since previous review. Incomplete branch: partial, 1 new, 2 pre-existing, 1 needs review. |
| 8 | CI packaging | Completed | `backend/pyproject.toml` builds/installs a local `bugdna` entry point; Action installs only pinned runtime dependencies. |
| 9 | Actual PR revisions | Completed | Action supplies exact target/head SHAs and full history; CLI resolves merge base, captures changed paths and exact-context renames, and distinguishes docs-only changes; fixture excludes unrelated target-only finding. |
| 10 | Useful report delivery | Completed (fixture-tested) | Read-only PR workflow writes a job summary and artifact; isolated publisher workflow creates or updates one bot-owned comment. Four mocked GitHub API tests cover create/update/stale/fork. Live publication remains unverified. |
| 11 | Permissions and fork PRs | Completed (fixture-tested) | Analysis job has read-only permissions. Separate publisher needs write scope and skips fork PRs. Fork publication behavior is covered with a fixture; no live fork run. |
| 12 | Retry/overlapping pushes | In progress | Per-PR concurrency cancels superseded runs; publisher rechecks the current head before writing. Stale-run behavior is unit-tested; no real overlapping GitHub run has been observed. |
| 13 | Repository configuration | Completed | Trusted merge-base `.bugdna.toml` supports include/exclude, disabled rules and bounded limits. Invalid config is rejected and policy changes cannot suppress findings. |
| 14 | GitHub integration milestone | Verification pending | Local fixtures pass; no authorized test repository or live GitHub publication performed. |
| 15–30 | Team persistence, product onboarding, evaluation, benchmark, release/pilot | Not started | Must proceed after CI/review-history scope; business validation requires real reviewers and explicit user authorization. |

## Current implementation

- Added `backend/app/intelligence/comparison.py`, a coverage-aware one-to-one matcher shared by saved-scan comparison and local PR review. Ambiguous repeated occurrences remain separate and require review.
- Added `backend/app/review_engine.py` to resolve revisions, compute merge base, read Python blobs through Git without checkout, apply target-branch config, run existing AST/Ruff detection and fingerprint logic, compare findings, and build versioned reports.
- Added `backend/app/cli.py` and the `bugdna` package entry point with text, Markdown and JSON output, optional previous-head comparison, and exit codes 0 (complete), 1 (partial report generated), 2 (request rejected).
- Added `backend/tests/test_review_engine.py` covering merge base, unrelated target changes, moved lines, exact-context renames, docs-only changes, fixed-since-previous, parse failure coverage, duplicate fingerprints, dirty worktree preservation, deterministic reports, policy changes, CLI JSON and unavailable revisions.
- Added `scripts/create_pr_demo.py` for isolated deterministic demo history.
- Added `.github/workflows/bugdna-review.yml`: PR open/synchronize/reopen/ready events, exact commits, prior head, read-only permissions, job summary and JSON artifact. It is advisory and does not post a PR comment.
- Added reusable composite action `.github/actions/review/action.yml` plus `docs/examples/bugdna-review.yml` for client repositories. The action uses the same local CLI and exposes Markdown/JSON report paths and analysis status.
- Added a separate privileged `workflow_run` publisher `.github/workflows/bugdna-comment.yml`. It checks same-repository/open/current-head status, validates the report schema and size, escapes untrusted report strings, and creates or updates only its own marked bot comment. No PR-controlled source or workflow artifact is executed in that write-enabled job.
- Added `.github/scripts/publish_pr_comment.cjs` and four Node tests for first comment creation, bot-owned comment updates, stale-head rejection, fork skip and mention neutralization. Added these tests to CI.
- Updated README with local setup, demo, Action behavior, permission scope and known publication limits.

## Verification evidence for this pass

- `cd backend && ../.venv/bin/python -m ruff check app tests`: passed.
- `cd backend && ../.venv/bin/python -m pytest -q`: 108 passed, zero failed, one Starlette/httpx deprecation warning.
- `node --test .github/scripts/*.test.cjs`: 4 passed, zero failed.
- `cd frontend && npm test -- --run`: 3 passed.
- `cd frontend && npm run typecheck`: passed.
- `cd frontend && npm run build`: passed.
- `cd backend && ../.venv/bin/python -m pip install . --no-deps` and `../.venv/bin/bugdna --help`: package build/install and CLI entry point passed.
- `.github/workflows/bugdna-review.yml`, `.github/workflows/bugdna-comment.yml`, `.github/actions/review/action.yml` and the customer example parsed as YAML. The composite action command was exercised locally against the Git fixture and returned `completed` with 1 new finding. GitHub-hosted workflows have not run.
- `cd frontend && npm test -- --run`: 3 passed; `npm run typecheck` and `npm run build` passed.
- Local service smoke check: backend `/health` returned `{"status":"ok"}` and frontend returned HTTP 200 at `http://127.0.0.1:3000`.
- Fixture reports were generated by the real CLI: intro `completed` with 1 new and 3 pre-existing; fixed head `completed`, with 1 issue fixed since the prior PR review; incomplete head `partial`, one syntax error at `legacy.py:1`, 1 new in `orders.py`, 2 pre-existing and 1 needs review. The incomplete CLI exit code was 1.
- GitHub Actions YAML was inspected but not executed on GitHub. No live comment publication occurred.

## Limitations and next exact task

- Local Git review is implemented and works with GenAI disabled. It analyzes Python source from commits and does not install project requirements or execute project source.
- GitHub Actions currently delivers a job summary and downloadable artifact; it does not create/update a durable PR comment. Action runtime and artifact quotas depend on GitHub plan/usage.
- Existing hosted GitHub routes still do not fetch trusted GitHub revisions or persist PR-review records. The local CLI is the first working integration as selected by the architecture decision.
- Customer project/user data is not submitted externally by the local review path. No live test repository, credentials, customer interview, pilot, payment, or deployment was used.
- Next task: run the reusable Action and separate publisher workflow on an authorized test repository to verify artifact transfer and real bot-comment creation/update. Then add durable PR review history and authenticated CI report ingestion for the existing web application. Existing tests cover config drift, renamed files, docs-only PRs, and simulated comment publication; no live GitHub run has occurred.
