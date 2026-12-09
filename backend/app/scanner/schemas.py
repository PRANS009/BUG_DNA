from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ScanRequest(BaseModel):
    project_path: str = Field(min_length=1, max_length=4096)


class SnippetScanRequest(BaseModel):
    filename: str = Field(default="collect.py", min_length=1, max_length=128)
    code: str = Field(min_length=1, max_length=32768)


class ScannerHealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    engine: Literal["python-ast"] = "python-ast"


class Location(BaseModel):
    line: int
    end_line: int
    column: int
    end_column: int


class ArgumentInfo(BaseModel):
    name: str
    kind: Literal[
        "positional_only", "positional", "keyword_only", "var_positional", "var_keyword"
    ]
    annotation: str | None
    default: str | None


class Symbol(Location):
    name: str
    qualified_name: str
    enclosing: str | None
    decorators: list[str]


class FunctionInfo(Symbol):
    arguments: list[ArgumentInfo]
    return_annotation: str | None
    is_async: bool
    is_method: bool
    is_nested: bool
    nested_functions: list[str] = Field(default_factory=list)


class ClassInfo(Symbol):
    bases: list[str]
    methods: list[str] = Field(default_factory=list)
    nested_classes: list[str] = Field(default_factory=list)


class ImportInfo(Location):
    kind: Literal["import", "from"]
    module: str | None
    level: int
    symbols: dict[str, str | None]
    enclosing: str | None
    # Keep repeated imports of the same symbol with different aliases.
    aliases: list[tuple[str, str | None]]


class CallInfo(Location):
    expression: str | None
    expression_type: str
    enclosing: str | None
    resolution: Literal["unresolved"] = "unresolved"


class ScanError(BaseModel):
    path: str
    category: Literal[
        "syntax",
        "encoding",
        "permission",
        "missing",
        "io",
        "changed",
        "size",
        "parser_limit",
        "timeout",
        "file_limit",
        "report_limit",
        "depth_limit",
        "analyzer",
    ]
    message: str
    line: int | None = None
    column: int | None = None
    end_line: int | None = None
    end_column: int | None = None


class Finding(Location):
    occurrence_id: UUID
    rule_id: str
    title: str
    description: str
    category: str
    severity: Literal["critical", "high", "medium", "low", "informational"]
    confidence: Literal["high", "medium", "low"]
    path: str
    enclosing: str | None
    evidence: str
    recommendation: str
    detection_method: str
    analyzer_version: str
    pattern_hash: str
    exact_fingerprint: str
    similarity_group: str
    historical_id: UUID | None = None
    historical_occurrences: int = 0
    lifecycle: Literal["new", "recurring", "reintroduced", "ambiguous", "untracked"] = (
        "new"
    )


class FileScanResult(BaseModel):
    findings: list[Finding] = Field(default_factory=list)
    path: str
    size_bytes: int = 0
    physical_lines: int = 0
    status: Literal["parsed", "failed", "skipped"] = "parsed"
    encoding: str | None = None
    content_hash: str | None = None
    functions: list[FunctionInfo] = Field(default_factory=list)
    classes: list[ClassInfo] = Field(default_factory=list)
    imports: list[ImportInfo] = Field(default_factory=list)
    calls: list[CallInfo] = Field(default_factory=list)
    error: ScanError | None = None


class ScanSummary(BaseModel):
    total_files: int = 0
    parsed_files: int = 0
    failed_files: int = 0
    skipped_files: int = 0
    total_lines: int = 0
    total_functions: int = 0
    total_classes: int = 0
    total_imports: int = 0
    total_calls: int = 0
    async_functions: int = 0
    nested_functions: int = 0
    total_methods: int = 0


class ScanReport(BaseModel):
    scan_id: UUID
    history_summary: dict[str, int] = Field(default_factory=dict)
    scanner_version: str
    started_at: datetime
    completed_at: datetime
    duration_seconds: float
    status: Literal["completed", "partial", "failed"]
    complete: bool
    limits: dict[str, int | float]
    summary: ScanSummary
    files: list[FileScanResult]
    errors: list[ScanError]
