"""Circulation subsystem: checkout, return, renewal, overdue handling.

This is the transactional heart of the platform. Every rule from the
policy, membership, fines and reservations subsystems is enforced here in
one place, and every transition writes an audit event.
"""
from __future__ import annotations

from datetime import date, timedelta

from .errors import CirculationError, NotFoundError
from .models import Loan
from .validation import parse_date


class CirculationService:
    def __init__(self, repo, members, fines, reservations, audit=None, notifications=None):
        self.repo = repo
        self.members = members
        self.fines = fines
        self.reservations = reservations
        self.audit = audit
        self.notifications = notifications

    # -- queries ---------------------------------------------------------------
    def get_loan(self, loan_id):
        loan = self.repo.get("loans", loan_id)
        if loan is None:
            raise NotFoundError(f"loan not found: {loan_id}")
        return loan

    def loans_for_member(self, member_id, *, active_only=False):
        loans = [l for l in self.repo.all("loans") if l.member_id == member_id]
        if active_only:
            loans = [l for l in loans if l.status == "active"]
        return sorted(loans, key=lambda l: (l.checked_out_on, l.loan_id))

    def active_loans(self):
        return [l for l in self.repo.all("loans") if l.status == "active"]

    def is_overdue(self, loan, *, on=None):
        on = parse_date(on) if on is not None else date.today()
        return loan.status == "active" and parse_date(loan.due_on) < on

    def overdue_days(self, loan, *, on=None):
        on = parse_date(on) if on is not None else date.today()
        return max(0, (on - parse_date(loan.due_on)).days)

    def overdue_loans(self, *, on=None):
        on = parse_date(on) if on is not None else date.today()
        return sorted((l for l in self.active_loans() if self.is_overdue(l, on=on)),
                      key=lambda l: l.due_on)

    def due_soon(self, *, on=None, within_days=3):
        on = parse_date(on) if on is not None else date.today()
        horizon = on + timedelta(days=within_days)
        return sorted(
            (l for l in self.active_loans() if on <= parse_date(l.due_on) <= horizon),
            key=lambda l: l.due_on)

    # -- transactions ------------------------------------------------------------
    def checkout(self, member_id, copy_id, *, on=None, actor="system"):
        on = parse_date(on) if on is not None else date.today()
        member = self.members.get_member(member_id)
        borrowable, reason = self.members.is_borrowable(member, on=on)
        if not borrowable:
            raise CirculationError(f"member cannot borrow: {reason}")
        if self.fines.is_blocked(member_id):
            raise CirculationError(
                f"member blocked by unpaid fines "
                f"({self.fines.balance(member_id):.2f} outstanding)")
        copy = self.repo.get("copies", copy_id)
        if copy is None:
            raise NotFoundError(f"copy not found: {copy_id}")
        ready = None
        if copy.status == "reserved":
            ready = self.reservations.ready_reservation_for(member_id, copy_id)
            if ready is None:
                raise CirculationError(f"copy {copy_id} is reserved for another member")
        elif copy.status != "available":
            raise CirculationError(f"copy {copy_id} is {copy.status} and cannot be loaned")
        max_loans, loan_days = self.repo.policy.for_tier(member.tier)
        if len(self.loans_for_member(member_id, active_only=True)) >= max_loans:
            raise CirculationError(f"loan limit reached ({max_loans} for tier {member.tier})")
        loan = Loan(
            loan_id=self.repo.next_id("LON"),
            copy_id=copy_id,
            isbn=copy.isbn,
            member_id=member_id,
            checked_out_on=on.isoformat(),
            due_on=(on + timedelta(days=loan_days)).isoformat(),
        )
        copy.status = "loaned"
        self.repo.put("loans", loan)
        if ready is not None:
            self.reservations.fulfil(ready, on=on)
        if self.audit:
            self.audit.record("checkout", loan.loan_id, actor=actor,
                              detail=f"{member_id} {copy_id} due {loan.due_on}", on=on)
        if self.notifications:
            book = self.repo.get("books", copy.isbn)
            self.notifications.notify(member_id, "loan_confirmed", on=on,
                                      title=book.title if book else copy.isbn,
                                      due_on=loan.due_on)
        return loan

    def checkout_by_isbn(self, member_id, isbn, *, branch_id=None, on=None, actor="system"):
        """Loan the first available copy of a title (optionally at a branch)."""
        from .validation import normalize_isbn
        isbn = normalize_isbn(isbn)
        # A ready hold for this member wins over a generally available copy.
        for reservation in self.reservations.for_member(member_id, active_only=True):
            if reservation.isbn == isbn and reservation.status == "ready" and reservation.copy_id:
                return self.checkout(member_id, reservation.copy_id, on=on, actor=actor)
        candidates = [c for c in self.repo.all("copies")
                      if c.isbn == isbn and c.status == "available"
                      and (branch_id is None or c.branch_id == branch_id)]
        if not candidates:
            raise CirculationError(f"no available copy of {isbn}")
        candidates.sort(key=lambda c: c.copy_id)
        return self.checkout(member_id, candidates[0].copy_id, on=on, actor=actor)

    def return_copy(self, copy_id, *, on=None, actor="system"):
        """Return a loaned copy. Returns (loan, fine_or_none)."""
        on = parse_date(on) if on is not None else date.today()
        copy = self.repo.get("copies", copy_id)
        if copy is None:
            raise NotFoundError(f"copy not found: {copy_id}")
        loan = next((l for l in self.active_loans() if l.copy_id == copy_id), None)
        if loan is None:
            raise CirculationError(f"copy {copy_id} is not on loan")
        return self._close_loan(loan, copy, on, actor)

    def return_loan(self, loan_id, *, on=None, actor="system"):
        on = parse_date(on) if on is not None else date.today()
        loan = self.get_loan(loan_id)
        if loan.status != "active":
            raise CirculationError(f"loan {loan_id} is already {loan.status}")
        copy = self.repo.get("copies", loan.copy_id)
        return self._close_loan(loan, copy, on, actor)

    def _close_loan(self, loan, copy, on, actor):
        loan.status = "returned"
        loan.returned_on = on.isoformat()
        overdue = self.overdue_days(loan, on=on)
        fine = None
        amount = self.repo.policy.fine_for_overdue(overdue)
        if amount > 0:
            book = self.repo.get("books", loan.isbn)
            title = book.title if book else loan.isbn
            fine = self.fines.assess(
                loan.member_id, amount,
                f"overdue {overdue} day(s): {title}",
                loan_id=loan.loan_id, on=on, actor=actor)
        if copy is not None:
            self.reservations.promote_next(loan.isbn, copy, on)
        if self.audit:
            self.audit.record("return", loan.loan_id, actor=actor,
                              detail=f"overdue={overdue} fine={amount:.2f}", on=on)
        return loan, fine

    def renew(self, loan_id, *, on=None, actor="system"):
        on = parse_date(on) if on is not None else date.today()
        loan = self.get_loan(loan_id)
        if loan.status != "active":
            raise CirculationError(f"loan {loan_id} is already {loan.status}")
        member = self.members.get_member(loan.member_id)
        borrowable, reason = self.members.is_borrowable(member, on=on)
        if not borrowable:
            raise CirculationError(f"member cannot renew: {reason}")
        if loan.renewals >= self.repo.policy.max_renewals:
            raise CirculationError(
                f"renewal limit reached ({self.repo.policy.max_renewals})")
        if self.reservations.has_waiting(loan.isbn, exclude_member=loan.member_id):
            raise CirculationError("title has waiting reservations and cannot be renewed")
        base = max(on, parse_date(loan.due_on))
        loan.due_on = (base + timedelta(days=self.repo.policy.renewal_days)).isoformat()
        loan.renewals += 1
        if self.audit:
            self.audit.record("renewal", loan_id, actor=actor,
                              detail=f"due {loan.due_on}", on=on)
        return loan

    def mark_lost(self, loan_id, *, on=None, actor="system"):
        """Close a loan as lost, assess the replacement fee. Returns (loan, fine)."""
        on = parse_date(on) if on is not None else date.today()
        loan = self.get_loan(loan_id)
        if loan.status != "active":
            raise CirculationError(f"loan {loan_id} is already {loan.status}")
        loan.status = "lost"
        loan.returned_on = on.isoformat()
        copy = self.repo.get("copies", loan.copy_id)
        if copy is not None:
            copy.status = "lost"
        book = self.repo.get("books", loan.isbn)
        title = book.title if book else loan.isbn
        fine = self.fines.assess(loan.member_id, self.repo.policy.lost_item_fee,
                                 f"lost item: {title}", loan_id=loan_id, on=on, actor=actor)
        if self.audit:
            self.audit.record("loan_lost", loan_id, actor=actor, on=on)
        return loan, fine

    def send_due_reminders(self, *, on=None, within_days=3):
        """Notify members whose loans are due soon or overdue. Returns count."""
        on = parse_date(on) if on is not None else date.today()
        if self.notifications is None:
            return 0
        sent = 0
        for loan in self.due_soon(on=on, within_days=within_days):
            book = self.repo.get("books", loan.isbn)
            self.notifications.notify(loan.member_id, "due_soon", on=on,
                                      title=book.title if book else loan.isbn,
                                      due_on=loan.due_on)
            sent += 1
        for loan in self.overdue_loans(on=on):
            book = self.repo.get("books", loan.isbn)
            self.notifications.notify(loan.member_id, "overdue", on=on,
                                      title=book.title if book else loan.isbn,
                                      due_on=loan.due_on)
            sent += 1
        return sent
