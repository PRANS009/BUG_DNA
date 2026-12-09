# BugDNA AI Security Architecture

## Core Security Controls

1. **Zero Execution of Scanned Code**: The AST scanner reads files safely via `os.O_NOFOLLOW` and parses them with `ast.parse()` / `ruff --stdin` without ever importing, `eval()`ing, or executing target project code.
2. **Path Containment & Symlink Protection**: Local workspace scanning and patch application validate canonical paths against explicitly configured `SCANNER_AUTHORIZED_ROOTS`, rejecting path traversal (`..`) and symbolic link escapes. Local filesystem scans are disabled when `APP_ENV=production`.
3. **Authentication, Ownership & Password Recovery**: User passwords are salted and hashed with `bcrypt`. Sessions use signed HS256 JWTs with expiration and per-user `token_version`. Password reset tokens are cryptographically random (`secrets.token_urlsafe`), stored only as SHA-256 digests with a 30-minute default TTL, rate-limited by normalized email and client IP, and consumed atomically—invalidating all prior JWT sessions and outstanding reset links. Every project, scan, finding, and dependency endpoint enforces `owner_id == current_user.id`.
4. **Approval-Bound Patching**: Generated fixes require explicit approval bound to `diff_hash` and `base_file_hash`. Stale patches are rejected with HTTP 409 if the source file changed. Rollback restores the preserved backup.
5. **Isolated Test Execution**: Untrusted generated tests are never executed directly on the host (`TEST_RUNNER_MODE=disabled` by default). When `docker` mode is enabled, tests run in an ephemeral container with `--network=none`, `--cap-drop=ALL`, `--security-opt=no-new-privileges`, and bounded CPU/memory/PIDs.
6. **Secret Redaction & AI Privacy**: Embedded credential findings (`BD107`) redact literal secret values. Optional Ollama AI calls are restricted to loopback origins and receive only allowlisted finding metadata.
7. **GitHub PR Guardian**: Stored tokens are encrypted at rest with authenticated keystream + HMAC-SHA256. Webhooks verify `X-Hub-Signature-256` and deduplicate `X-GitHub-Delivery` IDs. PR comments require explicit approval before publishing.

## Remaining Risks & Operational Guidance

- Set a strong random `AUTH_SECRET_KEY` (32+ bytes) and `GITHUB_WEBHOOK_SECRET` in production.
- Place the backend behind TLS (HTTPS) and restrict `CORS_ORIGINS` to your production frontend origin.
- Keep `TEST_RUNNER_MODE=disabled` unless running in a dedicated container host where ephemeral Docker sandboxes are permitted.
