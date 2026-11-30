import ast
import hashlib
import io
import os
import stat
import subprocess
import tokenize

from app.intelligence.rules.engine import detect
from app.scanner.analyzer import Analyzer
from app.scanner.discovery import io_error
from app.scanner.schemas import FileScanResult, ScanError


def scan_file(path, directory, name, max_bytes, disabled_rules=()):
    """Read a bounded regular file through its parent descriptor and parse it once."""
    result = FileScanResult(path=path)

    def fail(category, message, **coords):
        result.status = "skipped" if category == "size" else "failed"
        result.error = ScanError(
            path=path, category=category, message=message, **coords
        )
        return result

    try:
        flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
        with os.fdopen(os.open(name, flags, dir_fd=directory), "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                return fail("changed", "Entry is no longer a regular file")
            result.size_bytes = before.st_size
            if before.st_size > max_bytes:
                return fail("size", "File exceeds byte limit")
            data = stream.read(max_bytes + 1)
            after = os.fstat(stream.fileno())
            if len(data) > max_bytes:
                return fail("size", "File exceeds byte limit")
            if len(data) != before.st_size or before.st_mtime_ns != after.st_mtime_ns:
                return fail("changed", "File changed during reading")
    except OSError as exc:
        result.status = "failed"
        result.error = io_error(path, exc)
        return result
    try:
        result.encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
        source = data.decode(result.encoding).replace("\r\n", "\n").replace("\r", "\n")
    except (SyntaxError, UnicodeError, LookupError):
        return fail("encoding", "Invalid Python source encoding")
    result.content_hash = hashlib.sha256(data).hexdigest()
    result.physical_lines = source.count("\n") + int(
        bool(source) and not source.endswith("\n")
    )
    return analyze_source(source, result, disabled_rules)


def analyze_source(source, result, disabled_rules):
    """Analyze decoded Python text using the same limits for scans and review previews."""
    def fail(category, message, **coords):
        result.status = "failed"
        result.error = ScanError(path=result.path, category=category, message=message, **coords)
        return result

    try:
        tree = ast.parse(source, filename="<source>")
        # Cap the size of the expanded, typed representation on a small development machine.
        if sum(1 for _ in ast.walk(tree)) > 20000:
            return fail("parser_limit", "AST node budget exceeded")
        Analyzer(result).visit(tree)
        try:
            result.findings = detect(tree, source, result, disabled_rules)
        except (OSError, subprocess.SubprocessError, RuntimeError):
            return fail("analyzer", "Static analysis did not finish")
    except SyntaxError as exc:
        return fail(
            "syntax",
            "Invalid Python syntax",
            line=exc.lineno,
            end_line=exc.end_lineno,
            column=exc.offset,
            end_column=exc.end_offset,
        )
    except (RecursionError, MemoryError, ValueError, OverflowError):
        for collection in (
            result.functions,
            result.classes,
            result.imports,
            result.calls,
        ):
            collection.clear()
        return fail("parser_limit", "Source exceeded parser limits")
    return result
