"""Input validation helpers shared by services, API and CLI.

Every public entry point validates before mutating state, so bad data can
never reach the repository. All helpers raise :class:`ValidationError`.
"""
from __future__ import annotations

import re
from datetime import date, datetime

from .errors import ValidationError

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def require_text(value, field, *, max_length=500):
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field} must be a non-empty string", details={"field": field})
    value = value.strip()
    if len(value) > max_length:
        raise ValidationError(f"{field} exceeds {max_length} characters", details={"field": field})
    return value


def optional_text(value, field, *, max_length=2000, default=""):
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be a string", details={"field": field})
    value = value.strip()
    if len(value) > max_length:
        raise ValidationError(f"{field} exceeds {max_length} characters", details={"field": field})
    return value


def require_id(value, field="id"):
    value = require_text(value, field, max_length=80)
    if not _SLUG_RE.match(value):
        raise ValidationError(
            f"{field} may contain only letters, digits, '-' and '_'",
            details={"field": field, "value": value},
        )
    return value


def validate_email(value):
    value = require_text(value, "email", max_length=254).lower()
    if not _EMAIL_RE.match(value):
        raise ValidationError("email is not a valid address", details={"field": "email"})
    return value


def normalize_isbn(value):
    """Return the canonical ISBN-13 (digits only) or raise.

    Accepts ISBN-10 and ISBN-13, with or without hyphens/spaces. ISBN-10 is
    converted to its 978-prefixed ISBN-13 form so the catalog has one key
    space regardless of how a title was registered.
    """
    if not isinstance(value, str):
        raise ValidationError("isbn must be a string", details={"field": "isbn"})
    raw = re.sub(r"[-\s]", "", value).upper()
    if len(raw) == 10:
        if not re.match(r"^\d{9}[\dX]$", raw):
            raise ValidationError("isbn-10 has invalid characters", details={"field": "isbn"})
        total = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(raw))
        if total % 11 != 0:
            raise ValidationError("isbn-10 checksum mismatch", details={"field": "isbn"})
        core = "978" + raw[:9]
        return core + str(_isbn13_check_digit(core))
    if len(raw) == 13:
        if not raw.isdigit():
            raise ValidationError("isbn-13 must be digits", details={"field": "isbn"})
        if _isbn13_check_digit(raw[:12]) != int(raw[12]):
            raise ValidationError("isbn-13 checksum mismatch", details={"field": "isbn"})
        return raw
    raise ValidationError("isbn must be ISBN-10 or ISBN-13", details={"field": "isbn"})


def _isbn13_check_digit(first_twelve):
    total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(first_twelve))
    return (10 - total % 10) % 10


def validate_year(value, field="published_year"):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field} must be an integer year", details={"field": field})
    if value < 1000 or value > date.today().year + 1:
        raise ValidationError(f"{field} is out of range", details={"field": field, "value": value})
    return value


def validate_positive_int(value, field, *, maximum=None):
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValidationError(f"{field} must be a positive integer", details={"field": field})
    if maximum is not None and value > maximum:
        raise ValidationError(f"{field} must be at most {maximum}", details={"field": field})
    return value


def validate_non_negative_number(value, field):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ValidationError(f"{field} must be a non-negative number", details={"field": field})
    return round(float(value), 2)


def validate_choice(value, field, choices):
    if value not in choices:
        raise ValidationError(
            f"{field} must be one of {sorted(choices)}",
            details={"field": field, "value": value, "choices": sorted(choices)},
        )
    return value


def parse_date(value, field="date"):
    """Accept a ``date`` or an ISO ``YYYY-MM-DD`` string."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            pass
    raise ValidationError(f"{field} must be an ISO date (YYYY-MM-DD)", details={"field": field})


def validate_tags(value, field="tags"):
    if value is None:
        return []
    if isinstance(value, str):
        value = [t.strip() for t in value.split(",")]
    if not isinstance(value, (list, tuple)):
        raise ValidationError(f"{field} must be a list of strings", details={"field": field})
    tags, seen = [], set()
    for item in value:
        tag = require_text(item, field, max_length=60).lower()
        if tag not in seen:
            seen.add(tag)
            tags.append(tag)
    return tags
