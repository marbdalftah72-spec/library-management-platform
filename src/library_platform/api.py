"""API-like interface: a facade plus a transport-agnostic dispatcher.

``Library`` wires every subsystem over one repository. ``handle(method,
route, payload)`` mimics a REST API — status codes and JSON-able dicts —
without needing a web framework, so it can sit behind any HTTP layer or be
driven directly from tests and the CLI.
"""
from __future__ import annotations

from .analytics import AnalyticsService
from .audit import AuditLog
from .catalog import CatalogService
from .circulation import CirculationService
from .errors import ConflictError, LibraryError, NotFoundError, ValidationError
from .fines import FineService
from .import_export import ImportExportService
from .inventory import InventoryService
from .members import MemberService
from .notifications import NotificationService
from .policies import Policy
from .reporting import ReportingService
from .repository import Repository
from .reservations import ReservationService

_STATUS = {ValidationError: 400, NotFoundError: 404, ConflictError: 409}


class Library:
    """One object, every subsystem. The public entry point of the platform."""

    def __init__(self, repo=None, policy=None):
        self.repo = repo or Repository(policy=policy)
        self.audit = AuditLog(self.repo)
        self.notifications = NotificationService(self.repo)
        self.catalog = CatalogService(self.repo, audit=self.audit)
        self.inventory = InventoryService(self.repo, audit=self.audit)
        self.members = MemberService(self.repo, audit=self.audit,
                                     notifications=self.notifications)
        self.fines = FineService(self.repo, audit=self.audit,
                                 notifications=self.notifications)
        self.reservations = ReservationService(self.repo, audit=self.audit,
                                               notifications=self.notifications)
        self.circulation = CirculationService(
            self.repo, self.members, self.fines, self.reservations,
            audit=self.audit, notifications=self.notifications)
        self.reporting = ReportingService(self.repo, circulation=self.circulation,
                                          fines=self.fines)
        self.analytics = AnalyticsService(self.repo)
        self.import_export = ImportExportService(self.repo, self.catalog, self.members)

    @classmethod
    def open(cls, path):
        return cls(repo=Repository.load_or_new(path))

    def save(self, path):
        return self.repo.save(path)

    # -- dispatcher -------------------------------------------------------------
    def handle(self, method, route, payload=None):
        """Route a request. Returns ``(status_code, body_dict)``; never raises
        for domain errors — they become structured error bodies."""
        method = (method or "").upper()
        payload = payload or {}
        if not isinstance(payload, dict):
            return 400, {"error": "validation_error", "message": "payload must be an object"}
        parts = [p for p in (route or "").split("/") if p]
        try:
            return self._dispatch(method, parts, payload)
        except LibraryError as exc:
            status = _STATUS.get(type(exc), 422)
            return status, exc.to_dict()
        except (KeyError, TypeError, ValueError) as exc:
            return 400, {"error": "validation_error", "message": str(exc)}

    def _dispatch(self, method, parts, p):
        on = p.get("on")
        actor = p.get("actor", "api")
        # health / summary
        if parts == ["health"] and method == "GET":
            return 200, {"status": "ok", "counts": self.repo.counts()}
        if parts == ["summary"] and method == "GET":
            return 200, self.reporting.summary(on=on)
        if parts == ["policy"] and method == "GET":
            return 200, self.repo.policy.to_dict()
        # books
        if parts == ["books"] and method == "GET":
            books = self.catalog.search(
                p.get("query", ""), genre=p.get("genre"), author=p.get("author"),
                language=p.get("language"), format=p.get("format"), tag=p.get("tag"),
                available_only=bool(p.get("available_only")),
                sort=p.get("sort", "title"), limit=p.get("limit"),
                offset=p.get("offset", 0))
            return 200, {"books": [b.to_dict() for b in books], "count": len(books)}
        if parts == ["books"] and method == "POST":
            book = self.catalog.add_book(
                p["isbn"], p["title"], p["author"], genre=p.get("genre", "general"),
                published_year=p.get("published_year", 2000),
                publisher=p.get("publisher", ""), language=p.get("language", "en"),
                format=p.get("format", "paperback"), pages=p.get("pages", 0),
                tags=p.get("tags"), description=p.get("description", ""),
                actor=actor, on=on)
            return 201, book.to_dict()
        if len(parts) == 2 and parts[0] == "books" and method == "GET":
            return 200, self.catalog.get_book(parts[1]).to_dict()
        if len(parts) == 2 and parts[0] == "books" and method == "PATCH":
            fields = {k: v for k, v in p.items() if k not in ("actor", "on")}
            return 200, self.catalog.update_book(parts[1], actor=actor, on=on, **fields).to_dict()
        if len(parts) == 2 and parts[0] == "books" and method == "DELETE":
            return 200, self.catalog.remove_book(parts[1], actor=actor, on=on).to_dict()
        if len(parts) == 3 and parts[0] == "books" and parts[2] == "availability" and method == "GET":
            return 200, self.catalog.availability(parts[1])
        if len(parts) == 3 and parts[0] == "books" and parts[2] == "similar" and method == "GET":
            return 200, {"similar": self.analytics.similar_titles(parts[1], limit=p.get("limit", 5))}
        # branches & copies
        if parts == ["branches"] and method == "GET":
            return 200, {"branches": [b.to_dict() for b in self.inventory.list_branches()]}
        if parts == ["branches"] and method == "POST":
            branch = self.inventory.add_branch(
                p["branch_id"], p["name"], city=p.get("city", ""),
                capacity=p.get("capacity", 0), actor=actor, on=on)
            return 201, branch.to_dict()
        if parts == ["copies"] and method == "POST":
            copy = self.inventory.add_copy(
                p["isbn"], p["branch_id"], copy_id=p.get("copy_id"),
                condition=p.get("condition", "good"), shelf=p.get("shelf", ""),
                actor=actor, on=on)
            return 201, copy.to_dict()
        if len(parts) == 3 and parts[0] == "copies" and parts[2] == "transfer" and method == "POST":
            return 200, self.inventory.transfer_copy(parts[1], p["to_branch_id"],
                                                     actor=actor, on=on).to_dict()
        if len(parts) == 3 and parts[0] == "copies" and parts[2] == "status" and method == "POST":
            return 200, self.inventory.set_copy_status(parts[1], p["status"],
                                                       actor=actor, on=on).to_dict()
        # members
        if parts == ["members"] and method == "GET":
            members = self.members.list_members(status=p.get("status"), tier=p.get("tier"))
            return 200, {"members": [m.to_dict() for m in members], "count": len(members)}
        if parts == ["members"] and method == "POST":
            member = self.members.register(
                p["name"], p["email"], member_id=p.get("member_id"),
                tier=p.get("tier", "standard"),
                home_branch_id=p.get("home_branch_id", ""), on=on, actor=actor)
            return 201, member.to_dict()
        if len(parts) == 2 and parts[0] == "members" and method == "GET":
            return 200, self.members.get_member(parts[1]).to_dict()
        if len(parts) == 3 and parts[0] == "members" and method == "GET":
            member_id, view = parts[1], parts[2]
            if view == "statement":
                return 200, self.reporting.member_statement(member_id, on=on)
            if view == "recommendations":
                return 200, {"recommendations": self.analytics.recommend(
                    member_id, limit=p.get("limit", 5))}
            if view == "profile":
                return 200, self.analytics.member_profile(member_id, on=on)
            if view == "notifications":
                notes = self.notifications.inbox(member_id,
                                                 unread_only=bool(p.get("unread_only")))
                return 200, {"notifications": [n.to_dict() for n in notes]}
            if view == "loans":
                loans = self.circulation.loans_for_member(
                    member_id, active_only=bool(p.get("active_only")))
                return 200, {"loans": [l.to_dict() for l in loans]}
            if view == "fines":
                return 200, {"balance": self.fines.balance(member_id),
                             "fines": [f.to_dict() for f in self.fines.fines_for(member_id)]}
        if len(parts) == 3 and parts[0] == "members" and method == "POST":
            member_id, action = parts[1], parts[2]
            if action == "suspend":
                return 200, self.members.suspend(member_id, actor=actor, on=on,
                                                 reason=p.get("reason", "")).to_dict()
            if action == "reactivate":
                return 200, self.members.reactivate(member_id, actor=actor, on=on).to_dict()
            if action == "renew":
                return 200, self.members.renew_membership(
                    member_id, days=p.get("days"), on=on, actor=actor).to_dict()
            if action == "pay":
                return 200, self.fines.pay_amount(member_id, p["amount"], on=on, actor=actor)
            if action == "tier":
                return 200, self.members.set_tier(member_id, p["tier"],
                                                  actor=actor, on=on).to_dict()
        # loans / circulation
        if parts == ["loans"] and method == "POST":
            if p.get("copy_id"):
                loan = self.circulation.checkout(p["member_id"], p["copy_id"], on=on, actor=actor)
            elif p.get("isbn"):
                loan = self.circulation.checkout_by_isbn(
                    p["member_id"], p["isbn"], branch_id=p.get("branch_id"), on=on, actor=actor)
            else:
                raise ValidationError("loan requires copy_id or isbn")
            return 201, loan.to_dict()
        if parts == ["loans", "overdue"] and method == "GET":
            return 200, {"overdue": self.reporting.overdue_report(on=on)}
        if len(parts) == 3 and parts[0] == "loans" and method == "POST":
            loan_id, action = parts[1], parts[2]
            if action == "return":
                loan, fine = self.circulation.return_loan(loan_id, on=on, actor=actor)
                return 200, {"loan": loan.to_dict(),
                             "fine": fine.to_dict() if fine else None}
            if action == "renew":
                return 200, self.circulation.renew(loan_id, on=on, actor=actor).to_dict()
            if action == "lost":
                loan, fine = self.circulation.mark_lost(loan_id, on=on, actor=actor)
                return 200, {"loan": loan.to_dict(), "fine": fine.to_dict()}
        if parts == ["returns"] and method == "POST":
            loan, fine = self.circulation.return_copy(p["copy_id"], on=on, actor=actor)
            return 200, {"loan": loan.to_dict(), "fine": fine.to_dict() if fine else None}
        # reservations
        if parts == ["reservations"] and method == "POST":
            reservation = self.reservations.place(p["member_id"], p["isbn"], on=on, actor=actor)
            body = reservation.to_dict()
            body["position"] = self.reservations.position(reservation.reservation_id)
            return 201, body
        if len(parts) == 3 and parts[0] == "reservations" and parts[2] == "cancel" and method == "POST":
            return 200, self.reservations.cancel(parts[1], on=on, actor=actor).to_dict()
        # fines
        if len(parts) == 3 and parts[0] == "fines" and method == "POST":
            if parts[2] == "pay":
                return 200, self.fines.pay_fine(parts[1], on=on, actor=actor).to_dict()
            if parts[2] == "waive":
                return 200, self.fines.waive_fine(parts[1], reason=p.get("reason", ""),
                                                  actor=actor, on=on).to_dict()
        # reports & analytics
        if parts == ["reports", "top-books"] and method == "GET":
            return 200, {"top_books": self.reporting.top_books(limit=p.get("limit", 10))}
        if parts == ["reports", "top-members"] and method == "GET":
            return 200, {"top_members": self.reporting.top_members(limit=p.get("limit", 10))}
        if parts == ["reports", "genres"] and method == "GET":
            return 200, {"genres": self.reporting.genre_report()}
        if parts == ["reports", "branches"] and method == "GET":
            return 200, {"branches": self.reporting.branch_report()}
        if parts == ["reports", "inventory"] and method == "GET":
            return 200, self.reporting.inventory_health()
        if parts == ["analytics", "demand"] and method == "GET":
            return 200, {"demand": self.analytics.demand_forecast()}
        if parts == ["audit"] and method == "GET":
            events = self.audit.query(kind=p.get("kind"), subject=p.get("subject"),
                                      actor=p.get("actor"))
            return 200, {"events": [e.to_dict() for e in events],
                         "summary": self.audit.summary()}
        # maintenance sweeps
        if parts == ["maintenance", "expire-holds"] and method == "POST":
            return 200, {"expired": self.reservations.expire_ready(on=on)}
        if parts == ["maintenance", "expire-memberships"] and method == "POST":
            return 200, {"expired": self.members.expire_overdue_memberships(on=on)}
        if parts == ["maintenance", "reminders"] and method == "POST":
            return 200, {"sent": self.circulation.send_due_reminders(
                on=on, within_days=p.get("within_days", 3))}
        raise NotFoundError(f"no route for {method} /{'/'.join(parts)}")
