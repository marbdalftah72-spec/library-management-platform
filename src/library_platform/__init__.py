"""Library Management Platform.

A dependency-free library system: catalog, branches and copies,
membership, circulation, reservations, fines, notifications, reporting,
analytics, audit trail, CSV/JSON interchange and JSON persistence — exposed
through a service layer, an API-like dispatcher, and a CLI.
"""
from .api import Library
from .errors import (
    CirculationError,
    ConflictError,
    FineError,
    LibraryError,
    NotFoundError,
    PersistenceError,
    ReservationError,
    ValidationError,
)
from .models import Book, Branch, Copy, Fine, Loan, Member, Reservation
from .policies import Policy
from .repository import Repository
from .seed import seed_demo

__version__ = "1.0.0"
__all__ = [
    "Library", "Repository", "Policy", "seed_demo",
    "Book", "Branch", "Copy", "Member", "Loan", "Reservation", "Fine",
    "LibraryError", "ValidationError", "NotFoundError", "ConflictError",
    "CirculationError", "ReservationError", "FineError", "PersistenceError",
    "__version__",
]
