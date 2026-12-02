"""Coverage-aware one-to-one matching shared by saved scans and Git reviews."""

from collections import defaultdict
from dataclasses import dataclass

COMPARISON_STATES = {"new", "still_present", "resolved", "needs_review"}


@dataclass(frozen=True)
class ScanCoverage:
    """The metadata needed to make absence claims about a scan."""

    complete: bool
    files: dict[str, str]
    analyzer_config: dict | None


@dataclass(frozen=True)
class ComparisonDecision:
    state: str
    baseline: object | None
    current: object | None
    explanation: str
    ambiguous: bool = False


def _value(finding, name):
    if isinstance(finding, dict):
        return finding.get(name)
    return getattr(finding, name, None)


def _key(finding, path=None):
    return (
        _value(finding, "path") if path is None else path,
        _value(finding, "exact_fingerprint"),
        _value(finding, "enclosing"),
    )


def _covered(scan: ScanCoverage, finding, path: str | None = None) -> tuple[bool, str]:
    if scan.analyzer_config is None:
        return False, "This scan predates stored analyzer coverage metadata."
    rule_id = _value(finding, "rule_id")
    disabled = set(scan.analyzer_config.get("disabled_rules", []))
    if rule_id in disabled:
        return False, f"Rule {rule_id} was disabled in this scan."
    path = path or _value(finding, "path")
    file_status = scan.files.get(path)
    if file_status is not None:
        if file_status != "parsed":
            return (
                False,
                f"{path} was {file_status} and could not provide rule coverage.",
            )
        return True, f"{path} was parsed and {rule_id} was enabled."
    if scan.complete:
        return (
            True,
            f"The scan completed and {path} was not present in its discovered source tree.",
        )
    return False, f"{path} is absent from a partial scan; coverage is unknown."


def compare_occurrences(
    baseline_findings: list,
    current_findings: list,
    baseline: ScanCoverage,
    current: ScanCoverage,
    path_aliases: dict[str, str] | None = None,
) -> list[ComparisonDecision]:
    """Compare occurrences one-to-one, refusing ambiguous or unsupported absence claims."""
    path_aliases = path_aliases or {}
    inverse_aliases = {new: old for old, new in path_aliases.items()}
    old_groups, new_groups = defaultdict(list), defaultdict(list)
    for finding in baseline_findings:
        old_path = _value(finding, "path")
        old_groups[_key(finding, path_aliases.get(old_path, old_path))].append(
            finding
        )
    for finding in current_findings:
        new_groups[_key(finding)].append(finding)

    same_config = (
        baseline.analyzer_config is not None
        and current.analyzer_config is not None
        and baseline.analyzer_config == current.analyzer_config
    )
    decisions = []
    for key in sorted(
        set(old_groups) | set(new_groups),
        key=lambda k: (k[0] or "", k[2] or "", k[1] or ""),
    ):
        before, after = old_groups.get(key, []), new_groups.get(key, [])
        if len(before) > 1 or len(after) > 1:
            explanation = "Repeated occurrences share the same fingerprint and context; no one-to-one historical match is safe."
            decisions.extend(
                ComparisonDecision("needs_review", item, None, explanation, True)
                for item in before
            )
            decisions.extend(
                ComparisonDecision("needs_review", None, item, explanation, True)
                for item in after
            )
            continue
        if before and after:
            explanation = "The versioned BugDNA fingerprint, file and enclosing symbol match one-to-one. Line numbers may move without changing the match."
            old_path = _value(before[0], "path")
            new_path = _value(after[0], "path")
            if old_path != new_path:
                explanation += f" Git identified a rename from {old_path} to {new_path}; the exact fingerprint and symbol context matched."
            if not same_config:
                explanation += " Analyzer configuration differs, but this exact stored fingerprint still matches directly."
            decisions.append(
                ComparisonDecision("still_present", before[0], after[0], explanation)
            )
            continue
        if before:
            old_path = _value(before[0], "path")
            covered, explanation = _covered(
                current, before[0], path_aliases.get(old_path, old_path)
            )
            if (
                baseline.analyzer_config is not None
                and current.analyzer_config is not None
                and not same_config
            ):
                covered = False
                explanation = "Analyzer configuration or version differs between scans; absence cannot safely prove resolution."
            decisions.append(
                ComparisonDecision(
                    "resolved" if covered else "needs_review",
                    before[0],
                    None,
                    explanation,
                )
            )
            continue
        item = after[0]
        current_path = _value(item, "path")
        covered, explanation = _covered(
            baseline, item, inverse_aliases.get(current_path, current_path)
        )
        if (
            baseline.analyzer_config is not None
            and current.analyzer_config is not None
            and not same_config
        ):
            covered = False
            explanation = "Analyzer configuration or version differs between scans; the baseline cannot safely establish novelty."
        decisions.append(
            ComparisonDecision(
                "new" if covered else "needs_review", None, item, explanation
            )
        )
    return decisions
