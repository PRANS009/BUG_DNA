# Security boundaries

The development service trusts the local workstation user and binds to loopback. Workspace roots authorize access for that local process. Anyone able to reach the trusted-local routes can access local review operations. Project ownership applies to the database-backed APIs. Do not expose the development service on a shared network.

Use dedicated project copies owned by the scanner user. Restrict concurrent filesystem writers while applying or reverting a patch. Directory descriptors and revision checks reduce races. An unrelated process can still edit a file between the last check and replacement. Backups of proposed patches live in memory and expire on eviction or restart.

The runner receives regular Python files from the authorized project. It omits directory links, file links and non-Python secrets. A Python file itself can contain secrets. Container execution uses no network, host mounts or forwarded host environment, a read-only root, bounded tmpfs, a non-root user, dropped capabilities and CPU, memory, PID and time limits. The API returns a bounded status summary. A structural regression check establishes only that an observed syntax pattern changed. Real application behavior requires a reviewed behavioral test.

Local AI receives selected rule metadata and a user question. The service accepts a numeric loopback Ollama origin, validates structured responses and offers deterministic evidence when unavailable. Never put private credentials in a question. Keep the AI provider disabled unless intended.

Use a separate private signing key for each installation. Existing local encrypted GitHub tokens require the key used when they were stored. For webhook ingestion require a private signing secret. GitHub previews currently rely on caller-supplied file contents. Live repository authorization, fetching and publishing remain release gates.

CI review ingestion is opt-in. Project owners create a random project-scoped credential; only its SHA-256 digest is persisted. The trusted `workflow_run` publisher sends a bounded versioned report over HTTPS only after it validates the artifact against the current pull request and publishes the marked comment. The untrusted analysis job never receives the project token. The report omits raw source text, and the API validates repository identity and report schema before persistence. Revoke or rotate the token from that project's page. The publisher consumes only a bounded JSON artifact without executing its contents. Fork PRs do not receive project secrets and are not sent comments by the publisher.

Before a public rollout, verify isolated parser resource limits, per-account rate limits, ownership for every review resource, durable approvals and history reconciliation under concurrent scans, dependency advisories and browser end-to-end behavior. See PHASE_STATUS.md for current evidence.
