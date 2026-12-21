"""Membership subsystem: registration, tiers, lifecycle."""
from __future__ import annotations

from datetime import date, timedelta

from .errors import ConflictError, NotFoundError
from .models import MEMBER_TIERS, Member
from .validation import parse_date, require_id, require_text, validate_choice, validate_email


class MemberService:
    def __init__(self, repo, audit=None, notifications=None):
        self.repo = repo
        self.audit = audit
        self.notifications = notifications

    def register(self, name, email, *, member_id=None, tier="standard",
                 home_branch_id="", on=None, actor="system"):
        on = parse_date(on) if on is not None else date.today()
        email = validate_email(email)
        if any(m.email == email for m in self.repo.all("members")):
            raise ConflictError(f"email already registered: {email}")
        if home_branch_id and self.repo.get("branches", home_branch_id) is None:
            raise NotFoundError(f"branch not found: {home_branch_id}")
        if member_id is None:
            member_id = self.repo.next_id("MBR")
        else:
            member_id = require_id(member_id, "member_id")
            if self.repo.get("members", member_id) is not None:
                raise ConflictError(f"member already exists: {member_id}")
        member = Member(
            member_id=member_id,
            name=require_text(name, "name"),
            email=email,
            tier=validate_choice(tier, "tier", MEMBER_TIERS),
            status="active",
            joined_on=on.isoformat(),
            expires_on=(on + timedelta(days=self.repo.policy.membership_days)).isoformat(),
            home_branch_id=home_branch_id,
        )
        self.repo.put("members", member)
        if self.audit:
            self.audit.record("member_registered", member_id, actor=actor,
                              detail=member.tier, on=on)
        if self.notifications:
            self.notifications.notify(member_id, "welcome", on=on,
                                      name=member.name, expires_on=member.expires_on)
        return member

    def get_member(self, member_id):
        member = self.repo.get("members", member_id)
        if member is None:
            raise NotFoundError(f"member not found: {member_id}")
        return member

    def find_by_email(self, email):
        email = validate_email(email)
        for member in self.repo.all("members"):
            if member.email == email:
                return member
        raise NotFoundError(f"member not found for email: {email}")

    def suspend(self, member_id, *, actor="system", on=None, reason=""):
        member = self.get_member(member_id)
        if member.status == "suspended":
            raise ConflictError(f"member already suspended: {member_id}")
        member.status = "suspended"
        if self.audit:
            self.audit.record("member_suspended", member_id, actor=actor, detail=reason, on=on)
        return member

    def reactivate(self, member_id, *, actor="system", on=None):
        member = self.get_member(member_id)
        if member.status == "active":
            raise ConflictError(f"member already active: {member_id}")
        member.status = "active"
        if self.audit:
            self.audit.record("member_reactivated", member_id, actor=actor, on=on)
        return member

    def renew_membership(self, member_id, *, days=None, on=None, actor="system"):
        member = self.get_member(member_id)
        on = parse_date(on) if on is not None else date.today()
        days = days if days is not None else self.repo.policy.membership_days
        if not isinstance(days, int) or days <= 0:
            from .errors import ValidationError
            raise ValidationError("days must be a positive integer")
        base = max(on, parse_date(member.expires_on)) if member.expires_on else on
        member.expires_on = (base + timedelta(days=days)).isoformat()
        if member.status == "expired":
            member.status = "active"
        if self.audit:
            self.audit.record("member_renewed", member_id, actor=actor,
                              detail=member.expires_on, on=on)
        return member

    def set_tier(self, member_id, tier, *, actor="system", on=None):
        member = self.get_member(member_id)
        member.tier = validate_choice(tier, "tier", MEMBER_TIERS)
        if self.audit:
            self.audit.record("member_tier", member_id, actor=actor, detail=tier, on=on)
        return member

    def expire_overdue_memberships(self, *, on=None):
        """Sweep: mark active members past expiry as expired. Returns ids."""
        on = parse_date(on) if on is not None else date.today()
        expired = []
        for member in self.repo.all("members"):
            if member.status == "active" and member.expires_on and parse_date(member.expires_on) < on:
                member.status = "expired"
                expired.append(member.member_id)
                if self.audit:
                    self.audit.record("member_expired", member.member_id, on=on)
        return expired

    def is_borrowable(self, member, *, on=None):
        on = parse_date(on) if on is not None else date.today()
        if member.status != "active":
            return False, f"membership is {member.status}"
        if member.expires_on and parse_date(member.expires_on) < on:
            return False, "membership has expired"
        return True, ""

    def list_members(self, *, status=None, tier=None):
        members = self.repo.all("members")
        if status:
            members = [m for m in members if m.status == status]
        if tier:
            members = [m for m in members if m.tier == tier]
        return sorted(members, key=lambda m: m.member_id)
