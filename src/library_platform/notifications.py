"""Member notifications: an in-app inbox plus rendered message templates.

Delivery to email/SMS is intentionally out of scope for the stdlib core;
``render`` produces the exact text an outer transport would send.
"""
from __future__ import annotations

from datetime import date

from .errors import NotFoundError, ValidationError
from .models import Notification
from .validation import parse_date, require_text

TEMPLATES = {
    "due_soon": "Reminder: '{title}' is due on {due_on}.",
    "overdue": "Overdue: '{title}' was due on {due_on}. Please return it soon.",
    "hold_ready": "Good news: '{title}' is ready for pickup until {expires_on}.",
    "fine_assessed": "A fine of {amount:.2f} was assessed: {reason}.",
    "reservation_expired": "Your reservation for '{title}' has expired.",
    "welcome": "Welcome to the library, {name}. Your membership runs until {expires_on}.",
    "loan_confirmed": "You borrowed '{title}'. It is due on {due_on}.",
}


class NotificationService:
    def __init__(self, repo):
        self.repo = repo

    def render(self, kind, **context):
        template = TEMPLATES.get(kind)
        if template is None:
            raise ValidationError(f"unknown notification kind: {kind}")
        try:
            return template.format(**context)
        except KeyError as exc:
            raise ValidationError(f"missing template field {exc} for {kind}") from exc

    def notify(self, member_id, kind, *, on=None, **context):
        if self.repo.get("members", member_id) is None:
            raise NotFoundError(f"member not found: {member_id}")
        message = self.render(kind, **context)
        note = Notification(
            notification_id=self.repo.next_id("NTF"),
            member_id=member_id,
            kind=kind,
            message=message,
            created_on=(parse_date(on) if on is not None else date.today()).isoformat(),
        )
        return self.repo.put("notifications", note)

    def send_custom(self, member_id, message, *, on=None):
        if self.repo.get("members", member_id) is None:
            raise NotFoundError(f"member not found: {member_id}")
        note = Notification(
            notification_id=self.repo.next_id("NTF"),
            member_id=member_id,
            kind="custom",
            message=require_text(message, "message", max_length=1000),
            created_on=(parse_date(on) if on is not None else date.today()).isoformat(),
        )
        return self.repo.put("notifications", note)

    def inbox(self, member_id, *, unread_only=False):
        notes = [n for n in self.repo.all("notifications") if n.member_id == member_id]
        if unread_only:
            notes = [n for n in notes if not n.read]
        return sorted(notes, key=lambda n: (n.created_on, n.notification_id), reverse=True)

    def mark_read(self, notification_id):
        note = self.repo.get("notifications", notification_id)
        if note is None:
            raise NotFoundError(f"notification not found: {notification_id}")
        note.read = True
        return note

    def mark_all_read(self, member_id):
        count = 0
        for note in self.inbox(member_id, unread_only=True):
            note.read = True
            count += 1
        return count

    def unread_count(self, member_id):
        return len(self.inbox(member_id, unread_only=True))
