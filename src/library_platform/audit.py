"""Append-only audit trail: who did what to which record, and when."""
from __future__ import annotations

from datetime import date

from .models import AuditEvent
from .validation import parse_date


class AuditLog:
    def __init__(self, repo):
        self.repo = repo

    def record(self, kind, subject, *, actor="system", detail="", on=None):
        event = AuditEvent(
            event_id=self.repo.next_id("EVT"),
            kind=kind,
            actor=actor,
            subject=str(subject),
            occurred_on=(parse_date(on) if on is not None else date.today()).isoformat(),
            detail=detail,
        )
        return self.repo.put("audit_events", event)

    def query(self, *, kind=None, subject=None, actor=None, since=None, until=None):
        events = self.repo.all("audit_events")
        if kind:
            events = [e for e in events if e.kind == kind]
        if subject:
            events = [e for e in events if e.subject == str(subject)]
        if actor:
            events = [e for e in events if e.actor == actor]
        if since:
            events = [e for e in events if e.occurred_on >= str(since)]
        if until:
            events = [e for e in events if e.occurred_on <= str(until)]
        return sorted(events, key=lambda e: (e.occurred_on, e.event_id))

    def summary(self):
        counts = {}
        for event in self.repo.all("audit_events"):
            counts[event.kind] = counts.get(event.kind, 0) + 1
        return dict(sorted(counts.items()))
