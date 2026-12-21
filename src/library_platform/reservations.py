"""Reservations subsystem: fair FIFO hold queues per title."""
from __future__ import annotations

from datetime import date, timedelta

from .errors import NotFoundError, ReservationError
from .models import Reservation
from .validation import normalize_isbn, parse_date

ACTIVE = ("waiting", "ready")


class ReservationService:
    def __init__(self, repo, audit=None, notifications=None):
        self.repo = repo
        self.audit = audit
        self.notifications = notifications

    def place(self, member_id, isbn, *, on=None, actor="system"):
        on = parse_date(on) if on is not None else date.today()
        isbn = normalize_isbn(isbn)
        member = self.repo.get("members", member_id)
        if member is None:
            raise NotFoundError(f"member not found: {member_id}")
        if member.status != "active":
            raise ReservationError(f"membership is {member.status}")
        book = self.repo.get("books", isbn)
        if book is None:
            raise NotFoundError(f"book not found: {isbn}")
        mine = [r for r in self.repo.all("reservations")
                if r.member_id == member_id and r.status in ACTIVE]
        if any(r.isbn == isbn for r in mine):
            raise ReservationError("member already has an active reservation for this title")
        if len(mine) >= self.repo.policy.max_reservations:
            raise ReservationError(
                f"reservation limit reached ({self.repo.policy.max_reservations})")
        on_loan = [l for l in self.repo.all("loans")
                   if l.member_id == member_id and l.isbn == isbn and l.status == "active"]
        if on_loan:
            raise ReservationError("member already has this title on loan")
        reservation = Reservation(
            reservation_id=self.repo.next_id("RSV"),
            isbn=isbn, member_id=member_id, placed_on=on.isoformat(),
        )
        self.repo.put("reservations", reservation)
        if self.audit:
            self.audit.record("reservation_placed", reservation.reservation_id,
                              actor=actor, detail=f"{member_id} {isbn}", on=on)
        # If a copy sits available, the head of the queue claims it at once.
        if self.queue(isbn)[0].reservation_id == reservation.reservation_id:
            for copy in sorted(self.repo.all("copies"), key=lambda c: c.copy_id):
                if copy.isbn == isbn and copy.status == "available":
                    self._make_ready(reservation, copy, on)
                    break
        return reservation

    def get(self, reservation_id):
        reservation = self.repo.get("reservations", reservation_id)
        if reservation is None:
            raise NotFoundError(f"reservation not found: {reservation_id}")
        return reservation

    def queue(self, isbn):
        isbn = normalize_isbn(isbn)
        waiting = [r for r in self.repo.all("reservations")
                   if r.isbn == isbn and r.status in ACTIVE]
        return sorted(waiting, key=lambda r: (r.placed_on, r.reservation_id))

    def position(self, reservation_id):
        reservation = self.get(reservation_id)
        if reservation.status not in ACTIVE:
            return None
        for index, entry in enumerate(self.queue(reservation.isbn), start=1):
            if entry.reservation_id == reservation_id:
                return index
        return None

    def for_member(self, member_id, *, active_only=False):
        rows = [r for r in self.repo.all("reservations") if r.member_id == member_id]
        if active_only:
            rows = [r for r in rows if r.status in ACTIVE]
        return sorted(rows, key=lambda r: (r.placed_on, r.reservation_id))

    def cancel(self, reservation_id, *, on=None, actor="system"):
        on = parse_date(on) if on is not None else date.today()
        reservation = self.get(reservation_id)
        if reservation.status not in ACTIVE:
            raise ReservationError(f"reservation is already {reservation.status}")
        freed_copy = None
        if reservation.status == "ready" and reservation.copy_id:
            freed_copy = self.repo.get("copies", reservation.copy_id)
        reservation.status = "cancelled"
        if self.audit:
            self.audit.record("reservation_cancelled", reservation_id, actor=actor, on=on)
        if freed_copy is not None:
            self._release_copy(freed_copy, on)
        return reservation

    def expire_ready(self, *, on=None):
        """Expire ready holds past their pickup window; promote the queue."""
        on = parse_date(on) if on is not None else date.today()
        expired = []
        for reservation in list(self.repo.all("reservations")):
            if (reservation.status == "ready" and reservation.expires_on
                    and parse_date(reservation.expires_on) < on):
                copy = self.repo.get("copies", reservation.copy_id) if reservation.copy_id else None
                reservation.status = "expired"
                expired.append(reservation.reservation_id)
                if self.audit:
                    self.audit.record("reservation_expired", reservation.reservation_id, on=on)
                if self.notifications:
                    book = self.repo.get("books", reservation.isbn)
                    self.notifications.notify(
                        reservation.member_id, "reservation_expired", on=on,
                        title=book.title if book else reservation.isbn)
                if copy is not None:
                    self._release_copy(copy, on)
        return expired

    # -- hooks used by circulation -------------------------------------------
    def promote_next(self, isbn, copy, on):
        """Offer a just-freed copy to the head of the waiting queue."""
        for reservation in self.queue(isbn):
            if reservation.status == "waiting":
                self._make_ready(reservation, copy, on)
                return reservation
        copy.status = "available"
        return None

    def ready_reservation_for(self, member_id, copy_id):
        for reservation in self.repo.all("reservations"):
            if (reservation.member_id == member_id and reservation.copy_id == copy_id
                    and reservation.status == "ready"):
                return reservation
        return None

    def has_waiting(self, isbn, *, exclude_member=None):
        return any(r.status == "waiting" and r.member_id != exclude_member
                   for r in self.queue(isbn))

    def fulfil(self, reservation, *, on=None):
        reservation.status = "fulfilled"
        if self.audit:
            self.audit.record("reservation_fulfilled", reservation.reservation_id, on=on)
        return reservation

    # -- internals -------------------------------------------------------------
    def _make_ready(self, reservation, copy, on):
        reservation.status = "ready"
        reservation.copy_id = copy.copy_id
        reservation.ready_on = on.isoformat()
        reservation.expires_on = (on + timedelta(days=self.repo.policy.hold_days)).isoformat()
        copy.status = "reserved"
        if self.audit:
            self.audit.record("reservation_ready", reservation.reservation_id,
                              detail=copy.copy_id, on=on)
        if self.notifications:
            book = self.repo.get("books", reservation.isbn)
            self.notifications.notify(
                reservation.member_id, "hold_ready", on=on,
                title=book.title if book else reservation.isbn,
                expires_on=reservation.expires_on)

    def _release_copy(self, copy, on):
        self.promote_next(copy.isbn, copy, on)
