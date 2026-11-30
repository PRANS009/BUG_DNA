class ProjectError(Exception):
    """Safe HTTP status and public diagnostic for a request-level failure."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class ResourceLimit(Exception):
    """Cooperative budget exhausted."""
