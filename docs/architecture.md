# Architecture

The Next.js application uses an environment-specific API origin. FastAPI's application factory validates environment settings and creates a scanner service per process. Liveness is independent of scanning and storage.

Scanner request handlers run in FastAPI's synchronous worker pool. A non-blocking semaphore limits simultaneous scans. Discovery traverses a descriptor-pinned POSIX directory tree and opens children without following links. The parser reads one regular file at a time, detects its Python encoding, computes its digest and builds an AST. A lexical visitor extracts symbols, calls, and import statements. Orchestration accumulates typed metadata and errors within the configured report budget. The process-local service caches serialized results with bounded capacity and monotonic expiration.

Methods are functions defined directly inside a class. Nested functions are functions defined directly inside another function. Each async function, method and nested definition contributes once to the function total. Calls and import statements each count once per AST node. Call targets remain unresolved. The lexical context on a decorator or default refers to the surrounding scope. Lines count physical lines of decoded source, including malformed Python. Columns on AST nodes are zero-based UTF-8 byte offsets. Syntax errors use Python's one-based offsets.

File counts cover discovered candidates up to termination, including an omitted candidate that triggered the count or report limit. Excluded directories, symbolic links and special files are outside scan scope. Directory failures appear in report errors. A returned file diagnostic is usable coverage information even if that file could not be parsed. A scan producing only a scope error and no file records is failed. Empty in-scope projects complete.

## Rule engine and historical identity

The custom rules share the parsed AST with the structural visitor. Ruff reads bounded source over stdin with isolated configuration, no cache and no inline suppressions. Findings expose descriptive evidence without quoting credential literals. Uncertain security rules express potential behavior. Disable individual rules by setting DISABLED_RULES to a JSON list of IDs.

Each new scan creates new occurrence UUIDs. The exact fingerprint hashes the rule ID, lexical scope and location-independent AST dump. Meaningful operator and literal changes change the hash. The similarity group combines rule and AST node type. Historical reconciliation scopes exact matches to the project and relative file. Only complete coverage closes missing records. Untracked and ambiguous items retain their individual occurrence UUIDs. File renames currently start new historical records.

## Optional AI

The provider interface accepts a bounded metadata dictionary and returns a Pydantic-validated hypothesis. Only a numeric loopback origin is supported. The local Ollama request includes rule descriptions, severity, conditional impact, recurrence count and a user question. Repository comments, source, file paths and symbols are excluded from the provider payload. User questions are local inputs and undergo best-effort credential masking. One request at a time, limited context, bounded output, network timeouts and immediate model unloading constrain local resource use. The provider cannot use tools. Model output requires developer review.

## Persistence and user workflows

FastAPI creates an engine per application instance. Local SQLite creates missing tables on first database use. PostgreSQL uses the Alembic schema. Liveness and standalone scans can run independently of the database. Project scans write the scan session, file rows, errors, dependency graph, occurrences and fingerprint lifecycle changes in one transaction. The Projects page reads this history. The standalone scanner and its review tools currently keep their full structural reports and proposals in bounded process-local stores.

The approval service verifies the diff digest and file revision before replacing a UTF-8 source file using a pinned directory descriptor. Rollback checks the applied revision before restoring the saved content. Proposed regression tests can be inspected with the runner disabled. The optional runner streams a bounded tar archive of Python files into disposable container memory. Repository files never supply the container command or Docker options.

Saved scan sessions also retain an optional source digest and analyzer configuration snapshot for safe comparisons. The project comparison route pairs exact versioned fingerprints one-to-one, scoped by project-relative file and enclosing symbol. A unique pair is still present even if its line moved. Duplicate groups are marked for review rather than merged. New/resolved decisions require scan configuration and relevant file/rule coverage; partial files, rule disablement, changed analyzer configuration and pre-metadata historical rows produce needs-review explanations. Triage status and actor/timestamp history attach to a stable fingerprint separately from its scan lifecycle. Ambiguous occurrences cannot be triaged or inherit state.

The PR preview service analyzes caller-provided Python text through the same AST and rule path as the scanner. Reports belong to the reviewing account and expose per-file parse errors. A supplied commit identifier is a caller assertion until GitHub snapshot retrieval is implemented.
