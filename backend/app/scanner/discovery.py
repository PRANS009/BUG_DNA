import os
from contextlib import ExitStack, contextmanager
from pathlib import Path

from app.scanner.exceptions import ProjectError
from app.scanner.schemas import ScanError

EXCLUDED = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        "node_modules",
        "dist",
        "build",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "site-packages",
        ".tox",
        ".nox",
    }
)
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


@contextmanager
def project_directory(raw: str, roots: list[Path]):
    """Open each component relative to a pinned directory descriptor."""
    project = Path(raw)
    if not project.is_absolute() or ".." in project.parts or "\x00" in raw:
        raise ProjectError(
            400, "Expected an absolute project directory without traversal"
        )
    for configured in roots:
        if project.is_relative_to(configured):
            parts = configured.parts[1:] + project.relative_to(configured).parts
            break
    else:
        raise ProjectError(403, "Project directory is outside configured roots")
    with ExitStack() as stack:
        try:
            fd = os.open("/", DIRECTORY)
            stack.callback(os.close, fd)
            for component in parts:
                fd = os.open(component, DIRECTORY, dir_fd=fd)
                stack.callback(os.close, fd)
        except FileNotFoundError:
            raise ProjectError(404, "Project directory was not found") from None
        except NotADirectoryError:
            raise ProjectError(
                400, "Expected a directory without symbolic links"
            ) from None
        except OSError:
            raise ProjectError(403, "Cannot access project directory") from None
        yield fd


def io_error(path: str, exc: OSError) -> ScanError:
    if isinstance(exc, PermissionError):
        return ScanError(path=path, category="permission", message="Access denied")
    if isinstance(exc, FileNotFoundError):
        return ScanError(
            path=path, category="missing", message="Entry disappeared during scan"
        )
    return ScanError(path=path, category="io", message="Could not access entry safely")


def discover(fd, excluded, check_time, prefix=Path("."), depth=0):
    """Yield (relative path, containing descriptor, basename) or a directory diagnostic."""
    try:
        try:
            os.stat("pyvenv.cfg", dir_fd=fd, follow_symlinks=False)
            return
        except FileNotFoundError:
            pass
        with os.scandir(fd) as entries:
            for entry in entries:
                check_time()
                try:
                    entry.name.encode("utf-8")
                except UnicodeEncodeError:
                    yield ScanError(
                        path=str(prefix),
                        category="encoding",
                        message="Entry name cannot be represented as UTF-8",
                    )
                    continue
                path = prefix / entry.name
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name in excluded:
                            continue
                        if depth >= 64:
                            yield ScanError(
                                path=str(path),
                                category="depth_limit",
                                message="Directory depth limit reached",
                            )
                            continue
                        child = os.open(entry.name, DIRECTORY, dir_fd=fd)
                        try:
                            yield from discover(
                                child, excluded, check_time, path, depth + 1
                            )
                        finally:
                            os.close(child)
                    elif entry.name.endswith(".py") and entry.is_file(
                        follow_symlinks=False
                    ):
                        yield str(path), fd, entry.name
                except OSError as exc:
                    yield io_error(str(path), exc)
    except OSError as exc:
        yield io_error(str(prefix), exc)
