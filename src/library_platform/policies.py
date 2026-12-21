"""Circulation policy: one place for every tunable rule."""
from __future__ import annotations

from dataclasses import asdict, dataclass

from .errors import ValidationError

# Per-tier multipliers applied on top of the base policy.
TIER_RULES = {
    "standard": {"max_loans": 5, "loan_days": 14},
    "premium": {"max_loans": 12, "loan_days": 28},
    "staff": {"max_loans": 25, "loan_days": 60},
    "child": {"max_loans": 3, "loan_days": 14},
}


@dataclass
class Policy:
    loan_days: int = 14
    max_loans: int = 5
    max_renewals: int = 2
    renewal_days: int = 14
    fine_per_day: float = 0.50
    grace_days: int = 2
    max_fine: float = 25.00
    lost_item_fee: float = 40.00
    hold_days: int = 3
    max_reservations: int = 5
    fine_block_threshold: float = 10.00
    membership_days: int = 365

    def validate(self):
        for name in ("loan_days", "max_loans", "renewal_days", "hold_days", "membership_days"):
            if getattr(self, name) <= 0:
                raise ValidationError(f"policy {name} must be positive")
        for name in ("max_renewals", "grace_days", "max_reservations"):
            if getattr(self, name) < 0:
                raise ValidationError(f"policy {name} must be non-negative")
        for name in ("fine_per_day", "max_fine", "lost_item_fee", "fine_block_threshold"):
            if getattr(self, name) < 0:
                raise ValidationError(f"policy {name} must be non-negative")
        return self

    def for_tier(self, tier):
        """Effective (max_loans, loan_days) for a membership tier."""
        rule = TIER_RULES.get(tier)
        if rule is None:
            return self.max_loans, self.loan_days
        # A customised base policy scales the standard tier; other tiers keep
        # at least their table values so premium/staff never lose privilege.
        if tier == "standard":
            return self.max_loans, self.loan_days
        return max(rule["max_loans"], self.max_loans), max(rule["loan_days"], self.loan_days)

    def fine_for_overdue(self, overdue_days):
        billable = max(0, overdue_days - self.grace_days)
        return round(min(billable * self.fine_per_day, self.max_fine), 2)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        policy = cls(**{k: v for k, v in (data or {}).items() if k in cls.__dataclass_fields__})
        return policy.validate()
