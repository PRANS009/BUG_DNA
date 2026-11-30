"""Static module, class, and function dependency & impact analysis."""

from collections import defaultdict, deque
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.scanner.schemas import ScanReport


class GraphNode(BaseModel):
    id: str
    label: str
    kind: Literal["internal_module", "external_module", "unresolved_module", "class", "function"]
    file_path: str | None = None


class GraphEdge(BaseModel):
    source: str
    target: str
    kind: Literal["imports", "inherits", "calls"]
    confidence: Literal["confirmed", "inferred"]


class ImpactReport(BaseModel):
    target_file: str
    directly_impacted_files: list[str] = Field(default_factory=list)
    transitively_impacted_files: list[str] = Field(default_factory=list)
    regression_zones: list[str] = Field(default_factory=list)
    confidence_note: str


class DependencyGraphReport(BaseModel):
    scan_id: UUID
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)
    internal_modules: list[str] = Field(default_factory=list)
    external_dependencies: list[str] = Field(default_factory=list)
    unresolved_imports: list[str] = Field(default_factory=list)
    circular_dependencies: list[list[str]] = Field(default_factory=list)
    impact: ImpactReport | None = None
    limitations: list[str] = Field(default_factory=list)


def _path_to_module(rel_path: str) -> str:
    if rel_path.endswith("/__init__.py"):
        return rel_path[: -len("/__init__.py")].replace("/", ".")
    if rel_path == "__init__.py":
        return ""
    if rel_path.endswith(".py"):
        return rel_path[:-3].replace("/", ".")
    return rel_path.replace("/", ".")


def _resolve_relative_module(current_path: str, level: int, module: str | None) -> str | None:
    parts = _path_to_module(current_path).split(".") if _path_to_module(current_path) else []
    if not current_path.endswith("__init__.py") and parts:
        parts = parts[:-1]
    if level > 1:
        trim = level - 1
        if trim > len(parts):
            return None
        parts = parts[: len(parts) - trim]
    if module:
        parts.extend(module.split("."))
    return ".".join(p for p in parts if p) or None


def _find_cycles(adj: dict[str, set[str]]) -> list[list[str]]:
    visited: set[str] = set()
    on_stack: set[str] = set()
    stack: list[str] = []
    cycles: list[list[str]] = []
    seen_canonical: set[tuple[str, ...]] = set()

    def dfs(node: str) -> None:
        visited.add(node)
        on_stack.add(node)
        stack.append(node)
        for nxt in sorted(adj.get(node, ())):
            if nxt not in visited:
                dfs(nxt)
            elif nxt in on_stack:
                idx = stack.index(nxt)
                cycle = stack[idx:] + [nxt]
                core = cycle[:-1]
                min_i = min(range(len(core)), key=lambda i: core[i])
                canon = tuple(core[min_i:] + core[:min_i])
                if canon not in seen_canonical:
                    seen_canonical.add(canon)
                    cycles.append(cycle)
        stack.pop()
        on_stack.discard(node)

    for n in sorted(adj):
        if n not in visited:
            dfs(n)
    return cycles


def analyze_dependencies(
    report: ScanReport, target_file: str | None = None
) -> DependencyGraphReport:
    """Build static import, inheritance, and call graphs with cycle & impact analysis."""
    module_to_path: dict[str, str] = {}
    path_to_mod: dict[str, str] = {}
    for f in report.files:
        if f.status != "parsed":
            continue
        mod = _path_to_module(f.path)
        if mod:
            module_to_path[mod] = f.path
            path_to_mod[f.path] = mod

    nodes: dict[str, GraphNode] = {}
    edges: list[GraphEdge] = []
    edge_keys: set[tuple[str, str, str]] = set()
    internal_adj: dict[str, set[str]] = defaultdict(set)
    reverse_file_adj: dict[str, set[str]] = defaultdict(set)
    external_deps: set[str] = set()
    unresolved: set[str] = set()

    def add_node(node: GraphNode) -> None:
        if node.id not in nodes:
            nodes[node.id] = node

    def add_edge(edge: GraphEdge) -> None:
        key = (edge.source, edge.target, edge.kind)
        if key not in edge_keys:
            edge_keys.add(key)
            edges.append(edge)

    for f in report.files:
        if f.status != "parsed":
            continue
        src_mod = path_to_mod.get(f.path, f.path)
        src_id = f"mod:{f.path}"
        add_node(
            GraphNode(
                id=src_id,
                label=src_mod,
                kind="internal_module",
                file_path=f.path,
            )
        )

        # Imports
        for imp in f.imports:
            candidates: list[str] = []
            if imp.kind == "import":
                candidates.extend(imp.symbols.keys())
            else:
                if imp.level > 0:
                    resolved_mod = _resolve_relative_module(f.path, imp.level, imp.module)
                    if resolved_mod:
                        candidates.append(resolved_mod)
                        for sym in imp.symbols:
                            if sym != "*":
                                candidates.append(f"{resolved_mod}.{sym}")
                    else:
                        unresolved.add(f"{'.' * imp.level}{imp.module or ''}")
                elif imp.module:
                    candidates.append(imp.module)
                    for sym in imp.symbols:
                        if sym != "*":
                            candidates.append(f"{imp.module}.{sym}")

            matched_internal = False
            for cand in candidates:
                if cand in module_to_path:
                    tgt_path = module_to_path[cand]
                    tgt_id = f"mod:{tgt_path}"
                    add_node(
                        GraphNode(
                            id=tgt_id,
                            label=cand,
                            kind="internal_module",
                            file_path=tgt_path,
                        )
                    )
                    add_edge(
                        GraphEdge(
                            source=src_id,
                            target=tgt_id,
                            kind="imports",
                            confidence="confirmed",
                        )
                    )
                    if tgt_path != f.path:
                        internal_adj[f.path].add(tgt_path)
                        reverse_file_adj[tgt_path].add(f.path)
                    matched_internal = True

            if not matched_internal:
                if imp.kind == "from" and imp.level > 0 and imp.module:
                    unresolved.add(f"{'.' * imp.level}{imp.module}")
                    uid = f"unres:{'.' * imp.level}{imp.module}"
                    add_node(
                        GraphNode(
                            id=uid,
                            label=f"{'.' * imp.level}{imp.module}",
                            kind="unresolved_module",
                        )
                    )
                    add_edge(
                        GraphEdge(
                            source=src_id,
                            target=uid,
                            kind="imports",
                            confidence="inferred",
                        )
                    )
                else:
                    ext_names = (
                        [imp.module.split(".")[0]]
                        if imp.kind == "from" and imp.module
                        else [s.split(".")[0] for s in imp.symbols]
                    )
                    for top in ext_names:
                        if not top:
                            continue
                        external_deps.add(top)
                        eid = f"ext:{top}"
                        add_node(
                            GraphNode(id=eid, label=top, kind="external_module")
                        )
                        add_edge(
                            GraphEdge(
                                source=src_id,
                                target=eid,
                                kind="imports",
                                confidence="confirmed",
                            )
                        )

        # Classes & inheritance
        for cls in f.classes:
            cid = f"cls:{f.path}:{cls.qualified_name}"
            add_node(
                GraphNode(
                    id=cid,
                    label=cls.qualified_name,
                    kind="class",
                    file_path=f.path,
                )
            )
            for base in cls.bases:
                bid = f"cls_ref:{base}"
                add_node(GraphNode(id=bid, label=base, kind="class"))
                add_edge(
                    GraphEdge(
                        source=cid,
                        target=bid,
                        kind="inherits",
                        confidence="confirmed",
                    )
                )

        # Functions & syntactic calls
        for fn in f.functions:
            fid = f"fn:{f.path}:{fn.qualified_name}"
            add_node(
                GraphNode(
                    id=fid,
                    label=fn.qualified_name,
                    kind="function",
                    file_path=f.path,
                )
            )
        for call in f.calls:
            if not call.expression:
                continue
            caller_id = (
                f"fn:{f.path}:{call.enclosing}" if call.enclosing else src_id
            )
            if caller_id not in nodes:
                caller_id = src_id
            callee_id = f"call:{call.expression}"
            add_node(GraphNode(id=callee_id, label=call.expression, kind="function"))
            add_edge(
                GraphEdge(
                    source=caller_id,
                    target=callee_id,
                    kind="calls",
                    confidence="inferred",
                )
            )

    cycles = _find_cycles(internal_adj)
    impact = None
    if target_file:
        direct = sorted(reverse_file_adj.get(target_file, ()))
        seen = set(direct)
        queue = deque(direct)
        while queue:
            cur = queue.popleft()
            for dep in reverse_file_adj.get(cur, ()):
                if dep != target_file and dep not in seen:
                    seen.add(dep)
                    queue.append(dep)
        transitive = sorted(seen - set(direct))
        zones = sorted(seen | {target_file})
        impact = ImpactReport(
            target_file=target_file,
            directly_impacted_files=direct,
            transitively_impacted_files=transitive,
            regression_zones=zones,
            confidence_note="Impact is derived from static import edges; dynamic imports and runtime dispatch are not resolved.",
        )

    return DependencyGraphReport(
        scan_id=report.scan_id,
        nodes=list(nodes.values()),
        edges=edges,
        internal_modules=sorted(module_to_path.values()),
        external_dependencies=sorted(external_deps),
        unresolved_imports=sorted(unresolved),
        circular_dependencies=cycles,
        impact=impact,
        limitations=[
            "Dynamic imports (importlib.import_module, __import__) are not statically resolved.",
            "Call edges reflect syntactic call expressions rather than verified runtime dispatch targets.",
            "Conditional or monkey-patched dependencies are not evaluated at runtime.",
        ],
    )
