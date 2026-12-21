"""Fines subsystem: assessment, payment allocation, waivers, balances."""
from __future__ import annotations

from datetime import date

from .errors import FineError, NotFoundError, ValidationError
from .models import Fine
from .validation import parse_date, require_text, validate_non_negative_number


class FineService:
    def __init__(self, repo, audit=None, notifications=None):
        self.repo = repo
        self.audit = audit
        self.notifications = notifications

    def assess(self, member_id, amount, reason, *, loan_id="", on=None, actor="system"):
        if self.repo.get("members", member_id) is None:
            raise NotFoundError(f"member not found: {member_id}")
        amount = validate_non_negative_number(amount, "amount")
        if amount == 0:
            raise ValidationError("fine amount must be greater than zero")
        on = parse_date(on) if on is not None else date.today()
        fine = Fine(
            fine_id=self.repo.next_id("FNE"),
            member_id=member_id,
            loan_id=loan_id,
            amount=amount,
            reason=require_text(reason, "reason"),
            assessed_on=on.isoformat(),
        )
        self.repo.put("fines", fine)
        if self.audit:
            self.audit.record("fine_assessed", fine.fine_id, actor=actor,
                              detail=f"{member_id} {amount:.2f} {reason}", on=on)
        if self.notifications:
            self.notifications.notify(member_id, "fine_assessed", on=on,
                                      amount=amount, reason=reason)
        return fine

    def get_fine(self, fine_id):
        fine = self.repo.get("fines", fine_id)
        if fine is None:
            raise NotFoundError(f"fine not found: {fine_id}")
        return fine

    def fines_for(self, member_id, *, status=None):
        fines = [f for f in self.repo.all("fines") if f.member_id == member_id]
        if status:
            fines = [f for f in fines if f.status == status]
        return sorted(fines, key=lambda f: (f.assessed_on, f.fine_id))

    def balance(self, member_id):
        return round(sum(f.amount for f in self.fines_for(member_id, status="unpaid")), 2)

    def total_collected(self):
        return round(sum(f.amount for f in self.repo.all("fines") if f.status == "paid"), 2)

    def total_outstanding(self):
        return round(sum(f.amount for f in self.repo.all("fines") if f.status == "unpaid"), 2)

    def pay_fine(self, fine_id, *, on=None, actor="system"):
        fine = self.get_fine(fine_id)
        if fine.status != "unpaid":
            raise FineError(f"fine {fine_id} is already {fine.status}")
        on = parse_date(on) if on is not None else date.today()
        fine.status = "paid"
        fine.paid_on = on.isoformat()
        if self.audit:
            self.audit.record("fine_paid", fine_id, actor=actor,
                              detail=f"{fine.amount:.2f}", on=on)
        return fine

    def pay_amount(self, member_id, amount, *, on=None, actor="system"):
        """Allocate a payment to the oldest unpaid fines first.

        Partial coverage of a fine reduces its remaining amount in place;
        fully covered fines flip to ``paid``. Returns a receipt dict.
        """
        if self.repo.get("members", member_id) is None:
            raise NotFoundError(f"member not found: {member_id}")
        amount = validate_non_negative_number(amount, "amount")
        if amount == 0:
            raise ValidationError("payment amount must be greater than zero")
        balance = self.balance(member_id)
        if amount > balance:
            raise FineError(
                f"payment {amount:.2f} exceeds outstanding balance {balance:.2f}")
        on = parse_date(on) if on is not None else date.today()
        remaining, settled = amount, []
        for fine in self.fines_for(member_id, status="unpaid"):
            if remaining <= 0:
                break
            if remaining >= fine.amount:
                remaining = round(remaining - fine.amount, 2)
                fine.status = "paid"
                fine.paid_on = on.isoformat()
                settled.append(fine.fine_id)
            else:
                fine.amount = round(fine.amount - remaining, 2)
                remaining = 0.0
        if self.audit:
            self.audit.record("fine_payment", member_id, actor=actor,
                              detail=f"{amount:.2f} settled={settled}", on=on)
        return {"member_id": member_id, "paid": amount, "settled": settled,
                "balance": self.balance(member_id)}

    def waive_fine(self, fine_id, *, reason="", actor="system", on=None):
        fine = self.get_fine(fine_id)
        if fine.status != "unpaid":
            raise FineError(f"fine {fine_id} is already {fine.status}")
        fine.status = "waived"
        if self.audit:
            self.audit.record("fine_waived", fine_id, actor=actor, detail=reason, on=on)
        return fine

    def is_blocked(self, member_id):
        return self.balance(member_id) >= self.repo.policy.fine_block_threshold \
            and self.repo.policy.fine_block_threshold > 0
