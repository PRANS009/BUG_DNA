from pydantic import BaseModel

from app.scanner.schemas import Finding


class Explanation(BaseModel):
    reference: str
    confirmed_evidence: str
    static_inference: str
    trigger_conditions: str
    potential_impact: str
    related_symbols: list[str]
    module_imports: list[str]
    history: str
    recommendation: str
    runtime_observations: list[str]
    ai_hypotheses: list[str]


IMPACT = {
    "F821": (
        "Execution reaches the name lookup and no runtime binding supplies it.",
        "Name resolution could interrupt this execution path.",
    ),
    "F841": (
        "The local value was intended for a later calculation.",
        "A missing use could change the intended result.",
    ),
    "F401": (
        "The import has no intended side effect or public re-export.",
        "It could add unnecessary import-time work.",
    ),
    "BD101": (
        "A caller omits the argument and the function mutates its default.",
        "State could carry over between calls.",
    ),
    "BD102": (
        "Control reaches the preceding unconditional exit.",
        "The following statement cannot contribute to that path.",
    ),
    "BD103": (
        "An unexpected exception reaches this handler.",
        "The handler could intercept termination or cancellation.",
    ),
    "BD104": (
        "The handled exception occurs.",
        "The caller could observe incomplete work without a failure signal.",
    ),
    "BD105": (
        "The named function resolves to a Python evaluator and consumes untrusted input.",
        "Unintended instructions could run.",
    ),
    "BD106": (
        "The target is the standard subprocess API and input influences its command.",
        "Shell interpretation could change the intended operation.",
    ),
    "BD107": (
        "The literal is an active credential and someone can read the source.",
        "The credential could provide unauthorized access.",
    ),
    "BD108": (
        "The method is a database API and input influences the statement.",
        "Query structure could depart from the developer's intent.",
    ),
    "BD109": (
        "The removal API is reachable with an unintended path.",
        "A file outside the intended operation could be deleted.",
    ),
    "BD110": (
        "A caller relies on the declared return type.",
        "An implicit None could break downstream operations.",
    ),
    "BD111": (
        "The dictionary literal is constructed.",
        "A later equal key replaces the earlier value.",
    ),
    "BD112": (
        "The two implementations must evolve together.",
        "A future fix could reach only one implementation.",
    ),
    "BD113": (
        "The filename is used after it is selected.",
        "A different file could occupy that name before use.",
    ),
}


def explain(report, file, finding: Finding) -> Explanation:
    """Summarize evidence and conditional effects using only the selected scan."""
    trigger, impact = IMPACT[finding.rule_id]
    scope = finding.enclosing
    calls = [
        c.expression
        for c in file.calls
        if c.enclosing == scope and c.expression and c.expression.isidentifier()
    ]
    imports = [
        s
        for item in file.imports
        if item.enclosing in (None, scope)
        for s in ([item.module] if item.module else item.symbols)
    ]
    return Explanation(
        reference=f"{file.path}:{finding.line}-{finding.end_line}",
        confirmed_evidence=finding.evidence,
        static_inference=f"Static rule {finding.rule_id} identified this pattern with {finding.confidence} confidence.",
        trigger_conditions=trigger,
        potential_impact=impact,
        related_symbols=list(dict.fromkeys(([scope] if scope else []) + calls))[:16],
        module_imports=list(dict.fromkeys(imports))[:16],
        history=f"{finding.lifecycle}. Matched observations: {finding.historical_occurrences}.",
        recommendation=finding.recommendation,
        runtime_observations=[],
        ai_hypotheses=[],
    )
