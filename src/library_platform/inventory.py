"""Inventory subsystem: branches and physical copies."""
from __future__ import annotations

from datetime import date

from .errors import ConflictError, NotFoundError, ValidationError
from .models import COPY_STATUSES, Branch, Copy
from .validation import normalize_isbn, optional_text, require_id, require_text, validate_choice

CONDITIONS = {"new", "good", "worn", "damaged"}


class InventoryService:
    def __init__(self, repo, audit=None):
        self.repo = repo
        self.audit = audit

    # -- branches -----------------------------------------------------------
    def add_branch(self, branch_id, name, *, city="", capacity=0, actor="system", on=None):
        branch_id = require_id(branch_id, "branch_id")
        if self.repo.get("branches", branch_id) is not None:
            raise ConflictError(f"branch already exists: {branch_id}")
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 0:
            raise ValidationError("capacity must be a non-negative integer")
        branch = Branch(branch_id=branch_id, name=require_text(name, "name"),
                        city=optional_text(city, "city"), capacity=capacity)
        self.repo.put("branches", branch)
        if self.audit:
            self.audit.record("branch_added", branch_id, actor=actor, detail=branch.name, on=on)
        return branch

    def get_branch(self, branch_id):
        branch = self.repo.get("branches", branch_id)
        if branch is None:
            raise NotFoundError(f"branch not found: {branch_id}")
        return branch

    def list_branches(self):
        return sorted(self.repo.all("branches"), key=lambda b: b.branch_id)

    # -- copies ---------------------------------------------------------------
    def add_copy(self, isbn, branch_id, *, copy_id=None, condition="good",
                 shelf="", actor="system", on=None):
        isbn = normalize_isbn(isbn)
        if self.repo.get("books", isbn) is None:
            raise NotFoundError(f"book not found: {isbn}")
        self.get_branch(branch_id)
        if copy_id is None:
            copy_id = self.repo.next_id("CPY")
        else:
            copy_id = require_id(copy_id, "copy_id")
            if self.repo.get("copies", copy_id) is not None:
                raise ConflictError(f"copy already exists: {copy_id}")
        copy = Copy(
            copy_id=copy_id, isbn=isbn, branch_id=branch_id,
            condition=validate_choice(condition, "condition", CONDITIONS),
            shelf=optional_text(shelf, "shelf", max_length=40),
            acquired_on=(on or date.today()).isoformat(),
        )
        self.repo.put("copies", copy)
        if self.audit:
            self.audit.record("copy_added", copy_id, actor=actor,
                              detail=f"{isbn} @ {branch_id}", on=on)
        return copy

    def get_copy(self, copy_id):
        copy = self.repo.get("copies", copy_id)
        if copy is None:
            raise NotFoundError(f"copy not found: {copy_id}")
        return copy

    def copies_of(self, isbn, *, branch_id=None, status=None):
        isbn = normalize_isbn(isbn)
        copies = [c for c in self.repo.all("copies") if c.isbn == isbn]
        if branch_id:
            copies = [c for c in copies if c.branch_id == branch_id]
        if status:
            copies = [c for c in copies if c.status == status]
        return sorted(copies, key=lambda c: c.copy_id)

    def transfer_copy(self, copy_id, to_branch_id, *, actor="system", on=None):
        copy = self.get_copy(copy_id)
        self.get_branch(to_branch_id)
        if copy.status in ("loaned", "reserved"):
            raise ConflictError(f"copy {copy_id} is {copy.status} and cannot transfer")
        if copy.branch_id == to_branch_id:
            raise ConflictError(f"copy {copy_id} is already at {to_branch_id}")
        origin = copy.branch_id
        copy.branch_id = to_branch_id
        if self.audit:
            self.audit.record("copy_transferred", copy_id, actor=actor,
                              detail=f"{origin} -> {to_branch_id}", on=on)
        return copy

    def set_copy_status(self, copy_id, status, *, actor="system", on=None):
        """Manual status control for lost/damaged/maintenance/available.

        Loaned/reserved transitions belong to circulation/reservations and
        are refused here so the two subsystems cannot disagree.
        """
        copy = self.get_copy(copy_id)
        validate_choice(status, "status", COPY_STATUSES)
        if status in ("loaned", "reserved"):
            raise ValidationError("loaned/reserved are set by circulation, not manually")
        if copy.status in ("loaned", "reserved"):
            raise ConflictError(f"copy {copy_id} is {copy.status}; resolve that first")
        copy.status = status
        if status == "damaged":
            copy.condition = "damaged"
        if self.audit:
            self.audit.record("copy_status", copy_id, actor=actor, detail=status, on=on)
        return copy

    def retire_copy(self, copy_id, *, actor="system", on=None):
        copy = self.get_copy(copy_id)
        if copy.status in ("loaned", "reserved"):
            raise ConflictError(f"copy {copy_id} is {copy.status} and cannot be retired")
        self.repo.remove("copies", copy_id)
        if self.audit:
            self.audit.record("copy_retired", copy_id, actor=actor, detail=copy.isbn, on=on)
        return copy

    def branch_stock(self, branch_id):
        self.get_branch(branch_id)
        counts, titles = {}, set()
        for copy in self.repo.all("copies"):
            if copy.branch_id == branch_id:
                counts[copy.status] = counts.get(copy.status, 0) + 1
                titles.add(copy.isbn)
        return {"branch_id": branch_id, "copies": sum(counts.values()),
                "titles": len(titles), "by_status": counts}
