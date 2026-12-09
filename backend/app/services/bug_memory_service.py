"""Bug Memory service: incident-linked behavioral regression checks and bundled demo."""

import json
from datetime import UTC, datetime
from typing import Literal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.demo.order_export import (
    DEMO_ORDERS,
    export_orders_baseline,
    export_orders_broken_bulk,
    export_orders_fixed_bulk,
    export_orders_historical_bad,
    export_orders_unrelated_change,
    run_order_export_behavioral_check,
)
from app.models.db import BugMemory, BugMemoryCheckRun

Verdict = Literal[
    "regression_confirmed",
    "passed",
    "baseline_failed",
    "skipped",
    "runner_unavailable",
]

DEMO_CANDIDATES = {
    "broken": {
        "key": "broken",
        "label": "Broken candidate — Bulk export (PR #47)",
        "revision": "pr-47-bulk-export",
        "description": "Adds mode='bulk' using `row.get('quantity') or ''`, dropping 0 as blank.",
        "fn": export_orders_broken_bulk,
        "mode": "bulk",
        "code_excerpt": (
            "def export_orders(orders, *, mode='single'):\n"
            "    if mode == 'bulk':\n"
            "        qty = str(row.get('quantity') or '')  # treats 0 as missing!\n"
        ),
    },
    "fixed": {
        "key": "fixed",
        "label": "Fixed candidate — Bulk export fixed (PR #47)",
        "revision": "pr-47-bulk-fixed",
        "description": "Distinguishes `qty is None` from `qty == 0` in mode='bulk'.",
        "fn": export_orders_fixed_bulk,
        "mode": "bulk",
        "code_excerpt": (
            "def export_orders(orders, *, mode='single'):\n"
            "    if mode == 'bulk':\n"
            "        qty = '' if row.get('quantity') is None else str(row['quantity'])\n"
        ),
    },
    "unrelated": {
        "key": "unrelated",
        "label": "Unrelated passing change — Header trim (PR #48)",
        "revision": "pr-48-headers-trim",
        "description": "Trims SKU whitespace without altering zero-quantity serialization.",
        "fn": export_orders_unrelated_change,
        "mode": "bulk",
        "code_excerpt": (
            "def export_orders(orders, *, mode='single', trim_headers=True):\n"
            "    sku = str(row.get('sku', '')).strip()\n"
            "    qty = '' if row.get('quantity') is None else str(row['quantity'])\n"
        ),
    },
}


def compute_verdict(baseline_status: str, candidate_status: str) -> Verdict:
    """Only confirm a regression when baseline passes and candidate fails."""
    if baseline_status == "unavailable" or candidate_status == "unavailable":
        return "runner_unavailable"
    if baseline_status == "skipped" or candidate_status == "skipped":
        return "skipped"
    if baseline_status != "passed":
        return "baseline_failed"
    if candidate_status == "failed":
        return "regression_confirmed"
    if candidate_status == "passed":
        return "passed"
    return "runner_unavailable"


ReplayOutcome = Literal[
    "replay_verified",
    "bug_not_reproduced",
    "fix_not_verified",
    "setup_failed",
    "skipped",
    "runner_unavailable",
]


def compute_replay_outcome(bad_status: str, fixed_status: str) -> ReplayOutcome:
    """Replay is verified only when the bad revision fails and the fixed revision passes."""
    if bad_status == "unavailable" or fixed_status == "unavailable":
        return "runner_unavailable"
    if bad_status == "skipped" or fixed_status == "skipped":
        return "skipped"
    if bad_status == "error" or fixed_status == "error":
        return "setup_failed"
    if bad_status == "passed" and fixed_status == "passed":
        return "bug_not_reproduced"
    if bad_status == "failed" and fixed_status == "failed":
        return "fix_not_verified"
    if bad_status == "failed" and fixed_status == "passed":
        return "replay_verified"
    return "fix_not_verified"


class BugMemoryService:
    def __init__(self, settings):
        self.settings = settings
        self._last_demo_key = "broken"

    def draft_from_report(self, report_text: str) -> dict:
        text = report_text.strip()
        lower = text.lower()
        needs_clarification = "missing" not in lower and "none" not in lower and "null" not in lower
        clarification_q = (
            "Quantity missing (None) ho toh cell blank rehna chahiye ya zero?"
            if needs_clarification
            else ""
        )
        test_code = (
            "from app.demo.order_export import export_orders_baseline\n\n\n"
            "def test_export_orders_zero_quantity_preserved():\n"
            "    orders = [{'sku': 'SKU-101', 'quantity': 0}, {'sku': 'SKU-102', 'quantity': None}]\n"
            "    csv_text = export_orders_baseline(orders, mode='single')\n"
            "    assert 'SKU-101,0' in csv_text\n"
            "    assert 'SKU-102,' in csv_text\n"
        )
        return {
            "status": "draft",
            "incident_title": "Zero-quantity items dropped in CSV export"
            if "zero" in lower or "0" in lower
            else text[:120],
            "original_symptom": text,
            "input_example": json.dumps(DEMO_ORDERS),
            "observed_output": "SKU-101, (blank cell when quantity is 0)",
            "expected_behavior": (
                "Quantity 0 ho toh CSV cell mein '0' aana chahiye. "
                "Quantity missing (None) ho toh cell blank rahe."
            ),
            "clarification_question": clarification_q,
            "needs_developer_input": needs_clarification,
            "regression_test_name": "test_export_orders_zero_quantity_preserved",
            "generated_test_code": test_code,
        }

    def run_demo_replay(self) -> dict:
        bad_res = run_order_export_behavioral_check(
            export_orders_historical_bad, mode="single"
        )
        fixed_res = run_order_export_behavioral_check(
            export_orders_baseline, mode="single"
        )
        outcome = compute_replay_outcome(bad_res["status"], fixed_res["status"])
        return {
            "outcome": outcome,
            "label": "Replay verified" if outcome == "replay_verified" else outcome,
            "bad_revision": "v1.0-bad",
            "fixed_revision": "v1.1-fixed",
            "entry_point": "export_orders(orders, mode='single')",
            "input_example": json.dumps(DEMO_ORDERS),
            "expected_output": bad_res["expected_output"],
            "bad_actual_output": bad_res["actual_output"],
            "fixed_actual_output": fixed_res["actual_output"],
            "bad_status": bad_res["status"],
            "fixed_status": fixed_res["status"],
            "test_command": "pytest tests/test_order_export.py -k test_export_orders_zero_quantity_preserved",
        }

    def run_demo_cross_path(
        self, candidate_key: str = "broken", baseline_has_bulk: bool = True
    ) -> dict:
        cand = DEMO_CANDIDATES.get(candidate_key)
        if cand is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Unknown demo candidate key.",
            )

        single_base = run_order_export_behavioral_check(
            export_orders_baseline, mode="single"
        )
        single_cand = run_order_export_behavioral_check(cand["fn"], mode="single")
        single_verdict = compute_verdict(single_base["status"], single_cand["status"])

        bulk_cand = run_order_export_behavioral_check(cand["fn"], mode="bulk")
        if baseline_has_bulk:
            bulk_base = run_order_export_behavioral_check(
                export_orders_baseline, mode="bulk"
            )
            bulk_verdict = compute_verdict(bulk_base["status"], bulk_cand["status"])
            bulk_headline = (
                "Is change ne regression introduce kiya"
                if bulk_verdict == "regression_confirmed"
                else "Passed on bulk export path"
            )
            bulk_base_status = bulk_base["status"]
        else:
            bulk_verdict = (
                "new_path_failed" if bulk_cand["status"] == "failed" else "passed"
            )
            bulk_headline = (
                "Path baseline par exist nahi karta tha; candidate par rule fail hua"
                if bulk_cand["status"] == "failed"
                else "Path baseline par exist nahi karta tha; candidate par pass hua"
            )
            bulk_base_status = "not_in_baseline"

        return {
            "candidate_key": candidate_key,
            "candidate_revision": cand["revision"],
            "paths": [
                {
                    "path_id": "single_export",
                    "name": "Single-order CSV export",
                    "entry_point": "export_orders(orders, mode='single')",
                    "suggestion_reason": "Original incident path",
                    "state": "tested_passed" if single_verdict == "passed" else single_verdict,
                    "baseline_status": single_base["status"],
                    "candidate_status": single_cand["status"],
                    "verdict": single_verdict,
                    "headline": "Single-order export passed",
                    "expected_cell": single_cand["expected_cell"],
                    "actual_cell": single_cand["actual_cell"],
                },
                {
                    "path_id": "bulk_export",
                    "name": "Bulk CSV export",
                    "entry_point": "export_orders(orders, mode='bulk')",
                    "suggestion_reason": "Same quantity serializer / related export entry point",
                    "state": (
                        "regression_confirmed"
                        if bulk_verdict == "regression_confirmed"
                        else bulk_verdict
                    ),
                    "baseline_status": bulk_base_status,
                    "candidate_status": bulk_cand["status"],
                    "verdict": bulk_verdict,
                    "headline": bulk_headline,
                    "expected_cell": bulk_cand["expected_cell"],
                    "actual_cell": bulk_cand["actual_cell"],
                    "reason": bulk_cand["reason"],
                },
            ],
        }

    def run_demo_release_check(
        self,
        candidate_key: str = "broken",
        base_revision: str = "v1.4.2-fix",
        release_candidate_sha: str | None = None,
    ) -> dict:
        cand = DEMO_CANDIDATES.get(candidate_key)
        if cand is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Unknown demo candidate key.",
            )
        rc_sha = release_candidate_sha or cand["revision"]
        cross = self.run_demo_cross_path(candidate_key=candidate_key)
        items = []
        counts = {"passed": 0, "failed": 0, "skipped": 0, "unable_to_run": 0}
        for p in cross["paths"]:
            if p["verdict"] == "passed":
                bucket = "passed"
            elif p["verdict"] in ("regression_confirmed", "new_path_failed", "baseline_failed"):
                bucket = "failed"
            elif p["verdict"] == "skipped":
                bucket = "skipped"
            else:
                bucket = "unable_to_run"
            counts[bucket] += 1
            items.append(
                {
                    "id": p["path_id"],
                    "incident_title": "Zero-quantity items dropped in CSV export",
                    "path_name": p["name"],
                    "entry_point": p["entry_point"],
                    "bucket": bucket,
                    "verdict": p["verdict"],
                    "expected_cell": p["expected_cell"],
                    "actual_cell": p["actual_cell"],
                    "headline": p["headline"],
                }
            )
        total_ran = counts["passed"] + counts["failed"]
        return {
            "base_revision": base_revision,
            "release_candidate_sha": rc_sha,
            "summary_label": "No checks ran" if total_ran == 0 else f"{counts['passed']} passed, {counts['failed']} failed",
            "counts": counts,
            "unchecked_paths": [],
            "items": items,
        }

    def run_demo_check(self, candidate_key: str = "broken", head_sha: str | None = None) -> dict:
        cand = DEMO_CANDIDATES.get(candidate_key)
        if cand is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Unknown demo candidate key.",
            )
        self._last_demo_key = candidate_key

        baseline_res = run_order_export_behavioral_check(
            export_orders_baseline, mode="bulk"
        )
        candidate_res = run_order_export_behavioral_check(
            cand["fn"], mode=cand["mode"]
        )
        verdict = compute_verdict(baseline_res["status"], candidate_res["status"])

        replay = self.run_demo_replay()
        cross_path = self.run_demo_cross_path(candidate_key=candidate_key)
        release_check = self.run_demo_release_check(
            candidate_key=candidate_key,
            base_revision="v1.4.2-fix",
            release_candidate_sha=head_sha or cand["revision"],
        )
        resolved_head = head_sha or cand["revision"]
        now = datetime.now(UTC).isoformat()
        return {
            "demo_mode": True,
            "project": {
                "id": "demo-order-export",
                "name": "Order Export (Demo project)",
                "label": "Demo project",
            },
            "memory": {
                "id": "demo-memory-zero-qty",
                "status": "verified",
                "incident_title": "Zero-quantity items dropped in CSV export",
                "original_symptom": (
                    "Items with quantity=0 disappeared from exported CSV files because the "
                    "previous exporter treated 0 as falsy/missing."
                ),
                "expected_behavior": (
                    "When quantity is 0, the CSV cell must be '0'. "
                    "When quantity is missing (None), the CSV cell must stay blank."
                ),
                "input_example": json.dumps(DEMO_ORDERS),
                "source_fix_ref": "v1.4.2-fix (export_orders.py:24)",
                "regression_test_name": "test_bulk_export_preserves_zero_quantity",
                "verify_command": "pytest tests/test_order_export.py -k test_bulk_export_preserves_zero_quantity",
            },
            "candidate_key": cand["key"],
            "candidates": [
                {
                    "key": item["key"],
                    "label": item["label"],
                    "revision": item["revision"],
                    "description": item["description"],
                }
                for item in DEMO_CANDIDATES.values()
            ],
            "replay": replay,
            "cross_path": cross_path,
            "release_check": release_check,
            "check_run": {
                "id": f"demo-run-{cand['key']}-{resolved_head}",
                "candidate_label": cand["label"],
                "baseline_revision": "v1.4.2-fix",
                "candidate_revision": resolved_head,
                "baseline_status": baseline_res["status"],
                "candidate_status": candidate_res["status"],
                "verdict": verdict,
                "test_name": "test_bulk_export_preserves_zero_quantity",
                "expected_cell": candidate_res["expected_cell"],
                "actual_cell": candidate_res["actual_cell"],
                "expected_output": candidate_res["expected_output"],
                "actual_output": candidate_res["actual_output"],
                "baseline_output": baseline_res["actual_output"],
                "reason": candidate_res["reason"],
                "code_excerpt": cand["code_excerpt"],
                "created_at": now,
            },
            "pr_preview": {
                "mode": "Local PR preview",
                "repo_full_name": "demo/order-export",
                "pr_number": 47 if cand["key"] != "unrelated" else 48,
                "head_sha": resolved_head,
                "base_sha": "v1.4.2-fix",
                "title": cand["label"],
                "status": verdict,
                "relevant_incident": "Zero-quantity items dropped in CSV export",
                "input_used": json.dumps(DEMO_ORDERS),
                "path_tested": "export_orders(orders, mode='bulk')",
                "reproduce_command": "pytest tests/test_order_export.py -k test_bulk_export_preserves_zero_quantity",
                "comments_published": False,
                "summary": (
                    "Regression confirmed: bulk export path dropped quantity=0 as blank."
                    if verdict == "regression_confirmed"
                    else "Passed: zero-quantity behavior preserved across bulk export."
                ),
            },
        }

    def list_memories(self, db: Session, project_id: str, owner_id: str) -> list[dict]:
        rows = db.scalars(
            select(BugMemory)
            .where(
                BugMemory.project_id == project_id,
                BugMemory.owner_id == owner_id,
            )
            .order_by(BugMemory.created_at.desc())
        ).all()
        return [self._serialize_memory(db, row) for row in rows]

    def create_memory(
        self,
        db: Session,
        project_id: str,
        owner_id: str,
        payload: dict,
    ) -> dict:
        row = BugMemory(
            project_id=project_id,
            owner_id=owner_id,
            status="draft",
            incident_title=payload["incident_title"].strip(),
            original_symptom=payload["original_symptom"].strip(),
            affected_behavior=(payload.get("affected_behavior") or "").strip(),
            input_example=(payload.get("input_example") or "").strip(),
            observed_output=(payload.get("observed_output") or "").strip(),
            expected_behavior=payload["expected_behavior"].strip(),
            clarification_question=(payload.get("clarification_question") or "").strip(),
            clarification_answer=(payload.get("clarification_answer") or "").strip(),
            source_fix_ref=(payload.get("source_fix_ref") or "").strip(),
            source_bad_revision=(payload.get("source_bad_revision") or "").strip(),
            source_fixed_revision=(payload.get("source_fixed_revision") or "").strip(),
            related_paths_json=json.dumps(payload.get("related_paths") or []),
            regression_test_name=payload["regression_test_name"].strip(),
            regression_test_id=payload.get("regression_test_id"),
            verify_command=(payload.get("verify_command") or "").strip()
            or f"pytest -k {payload['regression_test_name'].strip()}",
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return self._serialize_memory(db, row)

    def run_memory_check(
        self,
        db: Session,
        memory: BugMemory,
        payload: dict,
    ) -> dict:
        baseline_status = payload.get("baseline_status")
        candidate_status = payload.get("candidate_status")

        # Never execute arbitrary PR code in the web server process.
        if baseline_status is None or candidate_status is None:
            if self.settings.test_runner_mode == "disabled":
                baseline_status = "unavailable"
                candidate_status = "unavailable"
                reason = (
                    "Isolated CI/Docker test runner is not configured "
                    "(TEST_RUNNER_MODE=disabled); host execution is disabled."
                )
            else:
                baseline_status = "unavailable"
                candidate_status = "unavailable"
                reason = "Supply isolated runner results or execute via CI workflow."
        else:
            reason = (payload.get("reason") or "").strip()

        verdict = compute_verdict(baseline_status, candidate_status)
        if not reason:
            if verdict == "regression_confirmed":
                reason = "Baseline passed and candidate failed the expected assertion."
            elif verdict == "baseline_failed":
                reason = "Baseline also failed; cannot attribute failure to candidate change."
            elif verdict == "skipped":
                reason = "Regression test was skipped."
            elif verdict == "passed":
                reason = "Baseline and candidate both passed."
            else:
                reason = "Runner unavailable."

        run = BugMemoryCheckRun(
            memory_id=memory.id,
            project_id=memory.project_id,
            owner_id=memory.owner_id,
            candidate_label=(payload.get("candidate_label") or "Candidate change").strip(),
            baseline_revision=(payload.get("baseline_revision") or "baseline").strip(),
            candidate_revision=(payload.get("candidate_revision") or "candidate").strip(),
            baseline_status=baseline_status,
            candidate_status=candidate_status,
            verdict=verdict,
            test_name=memory.regression_test_name,
            expected_output=(payload.get("expected_output") or memory.expected_behavior),
            actual_output=(payload.get("actual_output") or ""),
            reason=reason,
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        return self._serialize_run(run)

    def list_checks(self, db: Session, memory_id: str, owner_id: str) -> list[dict]:
        rows = db.scalars(
            select(BugMemoryCheckRun)
            .where(
                BugMemoryCheckRun.memory_id == memory_id,
                BugMemoryCheckRun.owner_id == owner_id,
            )
            .order_by(BugMemoryCheckRun.created_at.desc())
        ).all()
        return [self._serialize_run(r) for r in rows]

    def _serialize_memory(self, db: Session, row: BugMemory) -> dict:
        latest = db.scalar(
            select(BugMemoryCheckRun)
            .where(BugMemoryCheckRun.memory_id == row.id)
            .order_by(BugMemoryCheckRun.created_at.desc())
        )
        return {
            "id": row.id,
            "project_id": row.project_id,
            "status": row.status,
            "incident_title": row.incident_title,
            "original_symptom": row.original_symptom,
            "affected_behavior": row.affected_behavior,
            "input_example": row.input_example,
            "observed_output": row.observed_output,
            "expected_behavior": row.expected_behavior,
            "clarification_question": row.clarification_question,
            "clarification_answer": row.clarification_answer,
            "source_fix_ref": row.source_fix_ref,
            "source_bad_revision": row.source_bad_revision,
            "source_fixed_revision": row.source_fixed_revision,
            "related_paths": json.loads(row.related_paths_json or "[]"),
            "regression_test_name": row.regression_test_name,
            "regression_test_id": row.regression_test_id,
            "verify_command": row.verify_command,
            "created_at": row.created_at.isoformat(),
            "latest_check": self._serialize_run(latest) if latest else None,
        }

    def confirm_memory(self, db: Session, row: BugMemory, payload: dict) -> dict:
        if payload.get("expected_behavior"):
            row.expected_behavior = payload["expected_behavior"].strip()
        if payload.get("clarification_answer") is not None:
            row.clarification_answer = payload["clarification_answer"].strip()
        if payload.get("regression_test_name"):
            row.regression_test_name = payload["regression_test_name"].strip()
        if payload.get("regression_test_id") is not None:
            row.regression_test_id = payload["regression_test_id"]
        db.commit()
        db.refresh(row)
        return self._serialize_memory(db, row)

    def replay_memory(self, db: Session, row: BugMemory, payload: dict) -> dict:
        bad_rev = (payload.get("bad_revision") or row.source_bad_revision or "bad").strip()
        fixed_rev = (payload.get("fixed_revision") or row.source_fixed_revision or "fixed").strip()
        bad_status = payload.get("bad_status")
        fixed_status = payload.get("fixed_status")
        if bad_status is None or fixed_status is None:
            bad_status = "unavailable"
            fixed_status = "unavailable"
        outcome = compute_replay_outcome(bad_status, fixed_status)
        if outcome == "replay_verified":
            row.status = "verified"
            row.source_bad_revision = bad_rev
            row.source_fixed_revision = fixed_rev
            db.commit()
            db.refresh(row)
        return {
            "memory_id": row.id,
            "memory_status": row.status,
            "outcome": outcome,
            "bad_revision": bad_rev,
            "fixed_revision": fixed_rev,
            "bad_status": bad_status,
            "fixed_status": fixed_status,
            "bad_actual_output": payload.get("bad_actual_output") or "",
            "fixed_actual_output": payload.get("fixed_actual_output") or "",
            "expected_output": payload.get("expected_output") or row.expected_behavior,
            "test_command": row.verify_command,
        }

    def release_check_project(
        self, db: Session, project_id: str, owner_id: str, payload: dict
    ) -> dict:
        memories = db.scalars(
            select(BugMemory)
            .where(BugMemory.project_id == project_id, BugMemory.owner_id == owner_id)
            .order_by(BugMemory.created_at.desc())
        ).all()
        base_rev = (payload.get("base_revision") or "main").strip()
        rc_sha = (payload.get("release_candidate_sha") or "HEAD").strip()
        results_by_memory = payload.get("results_by_memory") or {}
        counts = {"passed": 0, "failed": 0, "skipped": 0, "unable_to_run": 0}
        items = []
        unchecked_paths = []
        for mem in memories:
            supplied = results_by_memory.get(mem.id)
            if supplied:
                run = self.run_memory_check(
                    db,
                    mem,
                    {
                        "candidate_label": f"Release {rc_sha}",
                        "baseline_revision": base_rev,
                        "candidate_revision": rc_sha,
                        **supplied,
                    },
                )
            else:
                run = self.run_memory_check(
                    db,
                    mem,
                    {
                        "candidate_label": f"Release {rc_sha}",
                        "baseline_revision": base_rev,
                        "candidate_revision": rc_sha,
                    },
                )
                unchecked_paths.append(mem.incident_title)
            verdict = run["verdict"]
            if verdict == "passed":
                bucket = "passed"
            elif verdict in ("regression_confirmed", "baseline_failed"):
                bucket = "failed"
            elif verdict == "skipped":
                bucket = "skipped"
            else:
                bucket = "unable_to_run"
            counts[bucket] += 1
            items.append(
                {
                    "memory_id": mem.id,
                    "incident_title": mem.incident_title,
                    "bucket": bucket,
                    "verdict": verdict,
                    "run": run,
                }
            )
        total_ran = counts["passed"] + counts["failed"]
        return {
            "project_id": project_id,
            "base_revision": base_rev,
            "release_candidate_sha": rc_sha,
            "summary_label": "No checks ran" if total_ran == 0 else f"{counts['passed']} passed, {counts['failed']} failed",
            "counts": counts,
            "unchecked_paths": unchecked_paths,
            "items": items,
        }

    def _serialize_run(self, row: BugMemoryCheckRun) -> dict:
        return {
            "id": row.id,
            "memory_id": row.memory_id,
            "project_id": row.project_id,
            "candidate_label": row.candidate_label,
            "baseline_revision": row.baseline_revision,
            "candidate_revision": row.candidate_revision,
            "baseline_status": row.baseline_status,
            "candidate_status": row.candidate_status,
            "verdict": row.verdict,
            "test_name": row.test_name,
            "expected_output": row.expected_output,
            "actual_output": row.actual_output,
            "reason": row.reason,
            "created_at": row.created_at.isoformat(),
        }
