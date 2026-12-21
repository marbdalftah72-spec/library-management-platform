"""Reporting subsystem: operational summaries as plain dicts/rows.

Every report returns JSON-friendly structures so the API, CLI and any
exporter share exactly one definition of each number.
"""
from __future__ import annotations

from collections import Counter
from datetime import date

from .validation import parse_date


class ReportingService:
    def __init__(self, repo, circulation=None, fines=None):
        self.repo = repo
        self.circulation = circulation
        self.fines = fines

    def summary(self, *, on=None):
        on = parse_date(on) if on is not None else date.today()
        copies = self.repo.all("copies")
        members = self.repo.all("members")
        loans = self.repo.all("loans")
        return {
            "generated_on": on.isoformat(),
            "titles": len(self.repo.all("books")),
            "copies": len(copies),
            "copies_available": sum(1 for c in copies if c.status == "available"),
            "copies_loaned": sum(1 for c in copies if c.status == "loaned"),
            "branches": len(self.repo.all("branches")),
            "members": len(members),
            "members_active": sum(1 for m in members if m.status == "active"),
            "loans_total": len(loans),
            "loans_active": sum(1 for l in loans if l.status == "active"),
            "loans_overdue": len(self.circulation.overdue_loans(on=on)) if self.circulation else 0,
            "reservations_active": sum(
                1 for r in self.repo.all("reservations") if r.status in ("waiting", "ready")),
            "fines_outstanding": self.fines.total_outstanding() if self.fines else 0.0,
            "fines_collected": self.fines.total_collected() if self.fines else 0.0,
        }

    def overdue_report(self, *, on=None):
        on = parse_date(on) if on is not None else date.today()
        rows = []
        for loan in self.circulation.overdue_loans(on=on):
            book = self.repo.get("books", loan.isbn)
            member = self.repo.get("members", loan.member_id)
            days = self.circulation.overdue_days(loan, on=on)
            rows.append({
                "loan_id": loan.loan_id,
                "isbn": loan.isbn,
                "title": book.title if book else "",
                "member_id": loan.member_id,
                "member_name": member.name if member else "",
                "due_on": loan.due_on,
                "overdue_days": days,
                "projected_fine": self.repo.policy.fine_for_overdue(days),
            })
        return rows

    def top_books(self, *, limit=10):
        counts = Counter(l.isbn for l in self.repo.all("loans"))
        rows = []
        for isbn, count in counts.most_common(limit):
            book = self.repo.get("books", isbn)
            rows.append({"isbn": isbn, "title": book.title if book else "",
                         "author": book.author if book else "", "loans": count})
        return rows

    def top_members(self, *, limit=10):
        counts = Counter(l.member_id for l in self.repo.all("loans"))
        rows = []
        for member_id, count in counts.most_common(limit):
            member = self.repo.get("members", member_id)
            rows.append({"member_id": member_id,
                         "name": member.name if member else "", "loans": count})
        return rows

    def genre_report(self):
        titles = Counter(b.genre for b in self.repo.all("books"))
        loans = Counter()
        for loan in self.repo.all("loans"):
            book = self.repo.get("books", loan.isbn)
            if book:
                loans[book.genre] += 1
        return [{"genre": g, "titles": titles[g], "loans": loans.get(g, 0)}
                for g in sorted(titles)]

    def branch_report(self):
        rows = []
        for branch in sorted(self.repo.all("branches"), key=lambda b: b.branch_id):
            copies = [c for c in self.repo.all("copies") if c.branch_id == branch.branch_id]
            rows.append({
                "branch_id": branch.branch_id,
                "name": branch.name,
                "city": branch.city,
                "copies": len(copies),
                "available": sum(1 for c in copies if c.status == "available"),
                "loaned": sum(1 for c in copies if c.status == "loaned"),
                "titles": len({c.isbn for c in copies}),
                "capacity": branch.capacity,
                "utilisation": round(len(copies) / branch.capacity, 3) if branch.capacity else None,
            })
        return rows

    def member_statement(self, member_id, *, on=None):
        on = parse_date(on) if on is not None else date.today()
        member = self.repo.get("members", member_id)
        if member is None:
            from .errors import NotFoundError
            raise NotFoundError(f"member not found: {member_id}")
        active = self.circulation.loans_for_member(member_id, active_only=True)
        return {
            "member": member.to_dict(),
            "active_loans": [
                {**l.to_dict(), "overdue": self.circulation.is_overdue(l, on=on)}
                for l in active],
            "total_loans": len(self.circulation.loans_for_member(member_id)),
            "fine_balance": self.fines.balance(member_id),
            "unpaid_fines": [f.to_dict() for f in self.fines.fines_for(member_id, status="unpaid")],
            "reservations": [r.to_dict() for r in self.repo.all("reservations")
                             if r.member_id == member_id and r.status in ("waiting", "ready")],
        }

    def circulation_by_month(self):
        counts = Counter(l.checked_out_on[:7] for l in self.repo.all("loans"))
        return [{"month": m, "loans": counts[m]} for m in sorted(counts)]

    def inventory_health(self):
        counts = Counter(c.status for c in self.repo.all("copies"))
        conditions = Counter(c.condition for c in self.repo.all("copies"))
        never_loaned = []
        loaned_isbns = {l.isbn for l in self.repo.all("loans")}
        for book in self.repo.all("books"):
            if book.isbn not in loaned_isbns:
                never_loaned.append(book.isbn)
        return {"by_status": dict(counts), "by_condition": dict(conditions),
                "titles_never_loaned": sorted(never_loaned)}
