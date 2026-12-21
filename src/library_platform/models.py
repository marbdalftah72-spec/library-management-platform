"""Domain models. Plain dataclasses with dict (de)serialisation.

Models carry data only; business rules live in the service modules so the
same records can be driven by the API facade, the CLI, or embedded code.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date

COPY_STATUSES = {"available", "loaned", "reserved", "lost", "damaged", "maintenance"}
MEMBER_STATUSES = {"active", "suspended", "expired"}
MEMBER_TIERS = {"standard", "premium", "staff", "child"}
LOAN_STATUSES = {"active", "returned", "lost"}
RESERVATION_STATUSES = {"waiting", "ready", "fulfilled", "cancelled", "expired"}
FINE_STATUSES = {"unpaid", "paid", "waived"}
BOOK_FORMATS = {"hardcover", "paperback", "ebook", "audiobook", "large_print"}


def _date_or_none(value):
    return value.isoformat() if isinstance(value, date) else value


@dataclass
class Book:
    isbn: str
    title: str
    author: str
    genre: str = "general"
    published_year: int = 2000
    publisher: str = ""
    language: str = "en"
    format: str = "paperback"
    pages: int = 0
    tags: list = field(default_factory=list)
    description: str = ""

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class Copy:
    copy_id: str
    isbn: str
    branch_id: str
    status: str = "available"
    condition: str = "good"
    shelf: str = ""
    acquired_on: str = ""

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class Branch:
    branch_id: str
    name: str
    city: str = ""
    capacity: int = 0

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class Member:
    member_id: str
    name: str
    email: str
    tier: str = "standard"
    status: str = "active"
    joined_on: str = ""
    expires_on: str = ""
    home_branch_id: str = ""

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class Loan:
    loan_id: str
    copy_id: str
    isbn: str
    member_id: str
    checked_out_on: str
    due_on: str
    returned_on: str = ""
    renewals: int = 0
    status: str = "active"

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class Reservation:
    reservation_id: str
    isbn: str
    member_id: str
    placed_on: str
    status: str = "waiting"
    ready_on: str = ""
    expires_on: str = ""
    copy_id: str = ""

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class Fine:
    fine_id: str
    member_id: str
    loan_id: str
    amount: float
    reason: str
    assessed_on: str
    status: str = "unpaid"
    paid_on: str = ""

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class Notification:
    notification_id: str
    member_id: str
    kind: str
    message: str
    created_on: str
    read: bool = False

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


@dataclass
class AuditEvent:
    event_id: str
    kind: str
    actor: str
    subject: str
    occurred_on: str
    detail: str = ""

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})
