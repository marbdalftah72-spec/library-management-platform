"""Typed errors raised by every subsystem of the platform."""


class LibraryError(Exception):
    """Base class for all domain errors. ``code`` is stable for API clients."""

    code = "library_error"

    def __init__(self, message, *, details=None):
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def to_dict(self):
        return {"error": self.code, "message": self.message, "details": self.details}


class ValidationError(LibraryError):
    code = "validation_error"


class NotFoundError(LibraryError):
    code = "not_found"


class ConflictError(LibraryError):
    code = "conflict"


class PermissionDeniedError(LibraryError):
    code = "permission_denied"


class CirculationError(LibraryError):
    code = "circulation_error"


class ReservationError(LibraryError):
    code = "reservation_error"


class FineError(LibraryError):
    code = "fine_error"


class PersistenceError(LibraryError):
    code = "persistence_error"
