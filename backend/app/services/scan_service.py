from collections import OrderedDict
from pathlib import Path
from threading import BoundedSemaphore, Lock
from time import monotonic

from app.intelligence.fingerprinting import History
from app.scanner.exceptions import ProjectError
from app.scanner.scanner_service import scan
from app.scanner.schemas import ScanReport


class ScanService:
    """Bound active scans and retain serialized reports in insertion order."""

    def __init__(self, settings, clock=monotonic):
        self.settings = settings
        self.clock = clock
        self.capacity = BoundedSemaphore(settings.scanner_max_concurrent_scans)
        self.lock = Lock()
        self.reports = OrderedDict()
        self.project_paths = {}
        self.history = History(project_limit=settings.scanner_max_stored_reports)
        self.active = set()

    def prune(self):
        while self.reports:
            scan_id, (expiry, _) = next(iter(self.reports.items()))
            if expiry > self.clock():
                break
            self.reports.popitem(last=False)
            self.project_paths.pop(scan_id, None)

    def execute(self, project):
        if self.settings.app_env == "production":
            raise ProjectError(403, "Local filesystem scans are disabled")
        if not self.capacity.acquire(blocking=False):
            raise ProjectError(429, "Scanner capacity reached")
        key = str(Path(project))
        with self.lock:
            if key in self.active:
                self.capacity.release()
                raise ProjectError(429, "Project is already being scanned")
            self.active.add(key)
        try:
            report = scan(project, self.settings)
            with self.lock:
                self.history.reconcile(key, report)
                payload = report.model_dump_json().encode()
                self.prune()
                while len(self.reports) >= self.settings.scanner_max_stored_reports:
                    evicted_id, _ = self.reports.popitem(last=False)
                    self.project_paths.pop(evicted_id, None)
                self.reports[report.scan_id] = (
                    self.clock() + self.settings.scanner_report_ttl_seconds,
                    payload,
                )
                self.project_paths[report.scan_id] = key
            return report
        finally:
            with self.lock:
                self.active.discard(key)
            self.capacity.release()

    def get(self, scan_id):
        with self.lock:
            self.prune()
            if scan_id not in self.reports:
                raise ProjectError(404, "Scan report unavailable")
            _, payload = self.reports[scan_id]
        return ScanReport.model_validate_json(payload)

    def get_project_path(self, scan_id) -> str | None:
        with self.lock:
            self.prune()
            return self.project_paths.get(scan_id)
