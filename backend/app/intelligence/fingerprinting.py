import hashlib
import json
from collections import Counter, OrderedDict
from dataclasses import dataclass
from uuid import UUID, uuid4


def fingerprint(*parts):
    payload = json.dumps(parts, separators=(",", ":"), ensure_ascii=True).encode()
    return "dna1:" + hashlib.sha256(payload).hexdigest()


@dataclass
class Record:
    identity: UUID
    state: str
    count: int
    last_scan: UUID


class History:
    """Match exact, unique observations inside a project. Caller serializes access."""

    def __init__(self, project_limit=20, record_limit=20000):
        self.projects = OrderedDict()
        self.project_limit = project_limit
        self.record_limit = record_limit

    def reconcile(self, project_key, report):
        if (
            project_key not in self.projects
            and len(self.projects) >= self.project_limit
        ):
            self.projects.popitem(last=False)
        records = self.projects.setdefault(project_key, {})
        self.projects.move_to_end(project_key)
        findings = [item for file in report.files for item in file.findings]
        keys = [(f.path, f.exact_fingerprint) for f in findings]
        counts = Counter(keys)
        for f, key in zip(findings, keys):
            record = records.get(key)
            if counts[key] > 1 or record and record.state == "ambiguous":
                f.lifecycle = "ambiguous"
                if record:
                    record.state = "ambiguous"
                elif len(records) < self.record_limit:
                    records[key] = Record(uuid4(), "ambiguous", 0, report.scan_id)
                continue
            if record is None:
                if len(records) >= self.record_limit:
                    f.lifecycle = "untracked"
                    continue
                record = Record(uuid4(), "open", 0, report.scan_id)
                records[key] = record
            f.lifecycle = (
                "reintroduced"
                if record.state == "resolved"
                else ("recurring" if record.count else "new")
            )
            record.state = "open"
            record.count += 1
            record.last_scan = report.scan_id
            f.historical_id = record.identity
            f.historical_occurrences = record.count
        if report.complete:
            for key, record in records.items():
                if key not in counts and record.state == "open":
                    record.state = "resolved"
        report.history_summary = dict(
            Counter(record.state for record in records.values())
        )
