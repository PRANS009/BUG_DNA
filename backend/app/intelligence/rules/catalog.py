from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    id: str
    name: str
    category: str
    severity: str
    confidence: str
    description: str
    recommendation: str
    nodes: tuple[str, ...]
    method: str = "AST"


RULES = {
    rule.id: rule
    for rule in [
        Rule(
            "F821",
            "Undefined name",
            "correctness",
            "high",
            "high",
            "A name has no visible binding.",
            "Define the name or correct its import.",
            ("Name",),
            "Ruff",
        ),
        Rule(
            "F841",
            "Unused local",
            "maintainability",
            "low",
            "high",
            "A local binding is never read.",
            "Review its purpose and preserve any side effects.",
            ("Name",),
            "Ruff",
        ),
        Rule(
            "F401",
            "Unused import",
            "maintainability",
            "low",
            "medium",
            "An imported name has no static reference.",
            "Check public re-exports before removing the import.",
            ("Import", "ImportFrom"),
            "Ruff",
        ),
        Rule(
            "BD101",
            "Mutable default argument",
            "correctness",
            "medium",
            "high",
            "A function default allocates a mutable container.",
            "Create a fresh value per invocation when shared state is unintended.",
            ("FunctionDef", "AsyncFunctionDef"),
        ),
        Rule(
            "BD102",
            "Unreachable statement",
            "correctness",
            "medium",
            "high",
            "An unconditional exit precedes this statement in the same block.",
            "Move or remove the unreachable statement.",
            ("stmt",),
        ),
        Rule(
            "BD103",
            "Bare exception handler",
            "reliability",
            "medium",
            "high",
            "The handler catches every exception.",
            "Catch the specific expected exception types.",
            ("ExceptHandler",),
        ),
        Rule(
            "BD104",
            "Silenced exception",
            "reliability",
            "low",
            "medium",
            "The handler discards the exception.",
            "Handle the expected failure or propagate it.",
            ("ExceptHandler",),
        ),
        Rule(
            "BD105",
            "Dynamic evaluation",
            "security",
            "high",
            "medium",
            "A call syntactically names a dynamic evaluation primitive.",
            "Use a constrained parser for the expected data format.",
            ("Call",),
        ),
        Rule(
            "BD106",
            "Shell-enabled subprocess",
            "security",
            "high",
            "medium",
            "The subprocess call explicitly enables shell interpretation.",
            "Use a fixed executable and an argument list.",
            ("Call",),
        ),
        Rule(
            "BD107",
            "Possible embedded credential",
            "security",
            "high",
            "medium",
            "A credential-like name receives a non-empty string literal.",
            "Move credentials to secret storage and rotate any real exposed credential.",
            ("Assign", "AnnAssign"),
        ),
        Rule(
            "BD108",
            "Constructed SQL statement",
            "security",
            "high",
            "medium",
            "A database-style execute call constructs its statement with interpolation.",
            "Bind data through the database driver's parameter interface.",
            ("Call",),
        ),
        Rule(
            "BD109",
            "Destructive file operation",
            "security",
            "medium",
            "low",
            "A filesystem removal API appears in the source.",
            "Validate ownership and the intended target before deletion.",
            ("Call",),
        ),
        Rule(
            "BD110",
            "Implicit empty return",
            "correctness",
            "medium",
            "high",
            "A function with a concrete return annotation has only a pass statement.",
            "Implement the declared result or change the contract.",
            ("FunctionDef", "AsyncFunctionDef"),
        ),
        Rule(
            "BD111",
            "Repeated dictionary key",
            "correctness",
            "medium",
            "high",
            "An equal literal key appears earlier in this dictionary.",
            "Choose distinct keys or remove the overwritten entry.",
            ("Dict",),
        ),
        Rule(
            "BD112",
            "Repeated function body",
            "maintainability",
            "informational",
            "high",
            "This file contains another function with the same multi-statement body.",
            "Review whether both definitions should share an implementation.",
            ("FunctionDef", "AsyncFunctionDef"),
        ),
        Rule(
            "BD113",
            "Insecure temporary filename",
            "security",
            "medium",
            "medium",
            "A call requests a temporary filename without reserving it.",
            "Create and open a temporary file atomically.",
            ("Call",),
        ),
    ]
}
