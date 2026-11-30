# Troubleshooting

| Symptom | Check |
| --- | --- |
| Project scan returns 403 | Use trusted local mode. Configure a canonical, absolute project directory in SCANNER_AUTHORIZED_ROOTS and restart. |
| Health works but account requests fail | Check database connectivity and migration revision. Liveness only checks the API process. |
| Sign-in expires after a restart | Set a stable private AUTH_SECRET_KEY before starting the backend. |
| Project history is empty after using Code Scanner | Open Projects, select the project and choose Scan project to save a scan in its history. |
| A fix returns 409 | Rescan the current revision and review a fresh proposal. Rollback refuses to overwrite intervening edits. |
| Test reports unavailable | Check the dedicated runner image and local Docker daemon. Keep the proposal for review until isolation is available. |
| AI returns unavailable | Check the configured local model tag, Ollama loopback endpoint and timeout. The response still includes deterministic evidence. |
| Loopback smoke fails at socket.bind | The execution environment must allow listening on localhost. In-process tests exercise the API independently. |
| An API change does not appear in the frontend | Set NEXT_PUBLIC_BACKEND_URL before building and rebuild the frontend. Verify the exact browser origin in CORS_ORIGINS. |
