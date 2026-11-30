"""Static rule execution on already parsed syntax and bounded local stdin."""

import ast
import hashlib
import json
import re
import subprocess
import sys
from collections import defaultdict
from itertools import pairwise
from pathlib import Path
from uuid import uuid4

from app.intelligence.fingerprinting import fingerprint
from app.intelligence.rules.catalog import RULES
from app.scanner.schemas import Finding


def name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return ".".join(filter(None, [name(node.value), node.attr]))
    return ""


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def detect(tree, source, file, disabled):
    """Return rule observations. Evidence summaries omit literal values."""
    findings = []
    symbols = sorted(
        [*file.classes, *file.functions], key=lambda item: (item.line, -item.end_line)
    )
    by_line = defaultdict(list)
    for node in ast.walk(tree):
        if hasattr(node, "lineno"):
            by_line[node.lineno].append(node)

    def emit(code, node, *, line=None, end_line=None, column=None, end_column=None):
        if code in disabled:
            return
        rule = RULES[code]
        row = line or node.lineno
        scope = next(
            (
                s.qualified_name
                for s in reversed(symbols)
                if s.line <= row <= s.end_line
            ),
            None,
        )
        structure = ast.dump(node, include_attributes=False)
        findings.append(
            Finding(
                occurrence_id=uuid4(),
                rule_id=code,
                title=rule.name,
                description=rule.description,
                category=rule.category,
                severity=rule.severity,
                confidence=rule.confidence,
                path=file.path,
                line=row,
                end_line=end_line or node.end_lineno,
                column=node.col_offset if column is None else column,
                end_column=node.end_col_offset if end_column is None else end_column,
                enclosing=scope,
                evidence=f"{type(node).__name__} at line {row}. {rule.description}",
                recommendation=rule.recommendation,
                detection_method=rule.method,
                analyzer_version="rules-1",
                pattern_hash=digest(structure),
                exact_fingerprint=fingerprint(code, scope, structure),
                similarity_group=fingerprint("group", code, type(node).__name__),
            )
        )

    seen_bodies = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = node.args
            for default in [*args.defaults, *args.kw_defaults]:
                if isinstance(
                    default,
                    (
                        ast.List,
                        ast.Dict,
                        ast.Set,
                        ast.ListComp,
                        ast.DictComp,
                        ast.SetComp,
                    ),
                ):
                    emit("BD101", default)
            if (
                isinstance(node.returns, ast.Name)
                and node.returns.id
                in {"int", "float", "bool", "str", "list", "dict", "tuple", "set"}
                and not node.decorator_list
                and len(node.body) == 1
                and isinstance(node.body[0], ast.Pass)
            ):
                emit("BD110", node)
            if len(node.body) >= 3:
                body = digest("|".join(ast.dump(s) for s in node.body))
                if body in seen_bodies:
                    emit("BD112", node)
                seen_bodies.add(body)
        if isinstance(node, ast.ExceptHandler):
            if node.type is None:
                emit("BD103", node)
            if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                emit("BD104", node.body[0])
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(
            node.value, ast.Constant
        ):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if (
                isinstance(node.value.value, str)
                and node.value.value
                and any(
                    re.search(
                        r"(?:password|passwd|api_key|access_token|secret_key)$",
                        name(t),
                        re.IGNORECASE,
                    )
                    for t in targets
                )
            ):
                emit("BD107", node)
        if isinstance(node, ast.Call):
            target = name(node.func)
            if target in {"eval", "exec", "builtins.eval", "builtins.exec"}:
                emit("BD105", node)
            if target in {
                "subprocess.run",
                "subprocess.call",
                "subprocess.Popen",
                "subprocess.check_call",
                "subprocess.check_output",
            } and any(
                kw.arg == "shell"
                and isinstance(kw.value, ast.Constant)
                and kw.value.value is True
                for kw in node.keywords
            ):
                emit("BD106", node)
            if target.endswith((".execute", ".executemany")) and node.args:
                query = node.args[0]
                if (
                    isinstance(query, ast.JoinedStr)
                    and any(isinstance(x, ast.FormattedValue) for x in query.values)
                    or (
                        isinstance(query, ast.BinOp)
                        and isinstance(query.op, (ast.Mod, ast.Add))
                        and isinstance(query.left, ast.Constant)
                        and isinstance(query.left.value, str)
                    )
                ):
                    emit("BD108", node)
            if target in {"os.remove", "os.unlink", "shutil.rmtree"}:
                emit("BD109", node)
            if target == "tempfile.mktemp":
                emit("BD113", node)
        if isinstance(node, ast.Dict):
            keys = set()
            for key in node.keys:
                if isinstance(key, ast.Constant):
                    if key.value in keys:
                        emit("BD111", key)
                    keys.add(key.value)
        for _, block in ast.iter_fields(node):
            if isinstance(block, list):
                for previous, current in pairwise(block):
                    if isinstance(
                        previous, (ast.Return, ast.Raise, ast.Break, ast.Continue)
                    ) and isinstance(current, ast.stmt):
                        emit("BD102", current)

    selected = sorted(
        code for code in RULES if code.startswith("F") and code not in disabled
    )
    if selected:
        result = subprocess.run(
            [
                str(Path(sys.executable).parent / "ruff"),
                "check",
                "--isolated",
                "--no-cache",
                "--ignore-noqa",
                "--output-format=json",
                "--select",
                ",".join(selected),
                "--stdin-filename",
                "module.py",
                "-",
            ],
            input=source.encode(),
            check=False,
            capture_output=True,
            cwd="/",
            timeout=5,
            env={"LANG": "C"},
        )
        if result.returncode not in (0, 1):
            raise RuntimeError("Static analyzer unavailable")
        lines = source.split("\n")
        for item in json.loads(result.stdout):
            start, end = item["location"], item["end_location"]
            column = len(lines[start["row"] - 1][: start["column"] - 1].encode())
            end_column = len(lines[end["row"] - 1][: end["column"] - 1].encode())
            candidates = by_line[start["row"]]
            node = min(
                candidates, key=lambda n: abs(n.col_offset - column), default=None
            )
            if node is not None and item["code"] in RULES:
                emit(
                    item["code"],
                    node,
                    line=start["row"],
                    end_line=end["row"],
                    column=column,
                    end_column=end_column,
                )
    return findings
