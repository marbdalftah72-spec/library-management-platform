"""In-memory repository with atomic JSON persistence.

The repository owns every collection. Services never keep private copies of
records, which keeps cross-subsystem views (reports, analytics) consistent.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading

from .errors import PersistenceError
from .models import AuditEvent, Book, Branch, Copy, Fine, Loan, Member, Notification, Reservation
from .policies import Policy

COLLECTIONS = {
    "books": Book,
    "copies": Copy,
    "branches": Branch,
    "members": Member,
    "loans": Loan,
    "reservations": Reservation,
    "fines": Fine,
    "notifications": Notification,
    "audit_events": AuditEvent,
}

_KEY_FIELDS = {
    "books": "isbn",
    "copies": "copy_id",
    "branches": "branch_id",
    "members": "member_id",
    "loans": "loan_id",
    "reservations": "reservation_id",
    "fines": "fine_id",
    "notifications": "notification_id",
    "audit_events": "event_id",
}

SCHEMA_VERSION = 1


class Repository:
    def __init__(self, policy=None):
        self.policy = (policy or Policy()).validate()
        self._lock = threading.RLock()
        for name in COLLECTIONS:
            setattr(self, name, {})
        self._counters = {}

    # -- id generation -----------------------------------------------------
    def next_id(self, prefix):
        with self._lock:
            self._counters[prefix] = self._counters.get(prefix, 0) + 1
            return f"{prefix}-{self._counters[prefix]:06d}"

    # -- generic collection access ----------------------------------------
    def put(self, collection, record):
        key = getattr(record, _KEY_FIELDS[collection])
        getattr(self, collection)[key] = record
        return record

    def get(self, collection, key):
        return getattr(self, collection).get(key)

    def remove(self, collection, key):
        return getattr(self, collection).pop(key, None)

    def all(self, collection):
        return list(getattr(self, collection).values())

    def counts(self):
        return {name: len(getattr(self, name)) for name in COLLECTIONS}

    # -- serialisation ------------------------------------------------------
    def to_dict(self):
        return {
            "schema_version": SCHEMA_VERSION,
            "policy": self.policy.to_dict(),
            "counters": dict(self._counters),
            "collections": {
                name: [record.to_dict() for record in getattr(self, name).values()]
                for name in COLLECTIONS
            },
        }

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
            raise PersistenceError("unsupported or missing schema_version")
        repo = cls(policy=Policy.from_dict(data.get("policy")))
        repo._counters = {str(k): int(v) for k, v in (data.get("counters") or {}).items()}
        collections = data.get("collections") or {}
        for name, model in COLLECTIONS.items():
            for raw in collections.get(name, []):
                try:
                    record = model.from_dict(raw)
                except Exception as exc:  # corrupt record in file
                    raise PersistenceError(f"corrupt {name} record: {exc}") from exc
                repo.put(name, record)
        return repo

    def save(self, path):
        """Atomically write JSON: temp file in same dir, then rename."""
        directory = os.path.dirname(os.path.abspath(path))
        os.makedirs(directory, exist_ok=True)
        payload = json.dumps(self.to_dict(), indent=2, sort_keys=True)
        fd, tmp = tempfile.mkstemp(dir=directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.write("\n")
            os.replace(tmp, path)
        except OSError as exc:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise PersistenceError(f"could not save database: {exc}") from exc
        return path

    @classmethod
    def load(cls, path):
        try:
            with open(path, encoding="utf-8") as handle:
                data = json.load(handle)
        except FileNotFoundError as exc:
            raise PersistenceError(f"database file not found: {path}") from exc
        except (OSError, json.JSONDecodeError) as exc:
            raise PersistenceError(f"could not read database: {exc}") from exc
        return cls.from_dict(data)

    @classmethod
    def load_or_new(cls, path):
        if path and os.path.exists(path):
            return cls.load(path)
        return cls()
