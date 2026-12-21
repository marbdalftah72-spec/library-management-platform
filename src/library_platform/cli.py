"""Command-line interface.

Usage pattern::

    python -m library_platform --db library.json demo
    python -m library_platform --db library.json search austen
    python -m library_platform --db library.json checkout MBR-000001 --isbn 978...
    python -m library_platform --db library.json report summary

Every command prints JSON (machine-readable, pipe-friendly). Mutating
commands persist the database atomically; read-only commands never write.
"""
from __future__ import annotations

import argparse
import json
import sys

from .api import Library
from .errors import LibraryError
from .seed import seed_demo

READ_ONLY = {"search", "books", "members", "statement", "balance", "report",
             "recommend", "notifications", "audit", "export-books", "health"}


def build_parser():
    parser = argparse.ArgumentParser(
        prog="library-platform",
        description="Library Management Platform: catalog, circulation, "
                    "reservations, fines, reporting.")
    parser.add_argument("--db", default="library.json",
                        help="JSON database file (default: library.json)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="create an empty database")
    demo = sub.add_parser("demo", help="seed demo data into an empty database")
    demo.add_argument("--on", default=None, help="seed date YYYY-MM-DD")

    p = sub.add_parser("add-branch", help="add a branch")
    p.add_argument("branch_id"); p.add_argument("name")
    p.add_argument("--city", default=""); p.add_argument("--capacity", type=int, default=0)

    p = sub.add_parser("add-book", help="catalogue a title")
    p.add_argument("isbn"); p.add_argument("title"); p.add_argument("author")
    p.add_argument("--genre", default="general")
    p.add_argument("--year", type=int, default=2000)
    p.add_argument("--publisher", default=""); p.add_argument("--pages", type=int, default=0)
    p.add_argument("--tags", default="", help="comma-separated")

    p = sub.add_parser("add-copy", help="add a physical copy")
    p.add_argument("isbn"); p.add_argument("branch_id")
    p.add_argument("--shelf", default=""); p.add_argument("--condition", default="good")

    p = sub.add_parser("register", help="register a member")
    p.add_argument("name"); p.add_argument("email")
    p.add_argument("--tier", default="standard"); p.add_argument("--branch", default="")
    p.add_argument("--on", default=None)

    p = sub.add_parser("search", help="search the catalog")
    p.add_argument("query", nargs="?", default="")
    p.add_argument("--genre", default=None); p.add_argument("--author", default=None)
    p.add_argument("--available", action="store_true")
    p.add_argument("--limit", type=int, default=None)

    sub.add_parser("books", help="list all titles")
    sub.add_parser("members", help="list all members")
    sub.add_parser("health", help="counts per collection")

    p = sub.add_parser("checkout", help="loan a copy or first available of an ISBN")
    p.add_argument("member_id")
    p.add_argument("--copy", default=None); p.add_argument("--isbn", default=None)
    p.add_argument("--branch", default=None); p.add_argument("--on", default=None)

    p = sub.add_parser("return", help="return a copy (or loan with --loan)")
    p.add_argument("copy_id", nargs="?", default=None)
    p.add_argument("--loan", default=None); p.add_argument("--on", default=None)

    p = sub.add_parser("renew", help="renew a loan")
    p.add_argument("loan_id"); p.add_argument("--on", default=None)

    p = sub.add_parser("reserve", help="place a reservation")
    p.add_argument("member_id"); p.add_argument("isbn"); p.add_argument("--on", default=None)

    p = sub.add_parser("cancel-reservation", help="cancel a reservation")
    p.add_argument("reservation_id"); p.add_argument("--on", default=None)

    p = sub.add_parser("pay", help="pay towards a member's fines")
    p.add_argument("member_id"); p.add_argument("amount", type=float)
    p.add_argument("--on", default=None)

    p = sub.add_parser("balance", help="a member's fine balance")
    p.add_argument("member_id")

    p = sub.add_parser("statement", help="full member statement")
    p.add_argument("member_id"); p.add_argument("--on", default=None)

    p = sub.add_parser("recommend", help="recommendations for a member")
    p.add_argument("member_id"); p.add_argument("--limit", type=int, default=5)

    p = sub.add_parser("notifications", help="a member's inbox")
    p.add_argument("member_id"); p.add_argument("--unread", action="store_true")

    p = sub.add_parser("report", help="run a report")
    p.add_argument("kind", choices=["summary", "overdue", "top-books", "top-members",
                                     "genres", "branches", "inventory", "demand"])
    p.add_argument("--on", default=None)

    p = sub.add_parser("audit", help="audit trail")
    p.add_argument("--kind", default=None); p.add_argument("--subject", default=None)

    p = sub.add_parser("export-books", help="catalog as CSV")
    p = sub.add_parser("import-books", help="import books CSV from a file")
    p.add_argument("path")

    p = sub.add_parser("api", help="call the API dispatcher: METHOD /route '{json}'")
    p.add_argument("method"); p.add_argument("route")
    p.add_argument("payload", nargs="?", default="{}")

    p = sub.add_parser("maintenance", help="run maintenance sweeps")
    p.add_argument("kind", choices=["expire-holds", "expire-memberships", "reminders"])
    p.add_argument("--on", default=None)
    return parser


def _emit(data):
    print(json.dumps(data, indent=2, ensure_ascii=False, default=str))


def run(argv=None):
    args = build_parser().parse_args(argv)
    library = Library.open(args.db)
    cmd = args.command
    try:
        if cmd == "init":
            result = {"db": args.db, "counts": library.repo.counts()}
        elif cmd == "demo":
            from .validation import parse_date
            result = seed_demo(library, on=parse_date(args.on) if args.on else None)
        elif cmd == "add-branch":
            result = library.inventory.add_branch(
                args.branch_id, args.name, city=args.city, capacity=args.capacity).to_dict()
        elif cmd == "add-book":
            result = library.catalog.add_book(
                args.isbn, args.title, args.author, genre=args.genre,
                published_year=args.year, publisher=args.publisher,
                pages=args.pages, tags=args.tags or None).to_dict()
        elif cmd == "add-copy":
            result = library.inventory.add_copy(
                args.isbn, args.branch_id, shelf=args.shelf,
                condition=args.condition).to_dict()
        elif cmd == "register":
            result = library.members.register(
                args.name, args.email, tier=args.tier,
                home_branch_id=args.branch, on=args.on).to_dict()
        elif cmd == "search":
            books = library.catalog.search(args.query, genre=args.genre,
                                           author=args.author,
                                           available_only=args.available,
                                           limit=args.limit)
            result = {"count": len(books), "books": [b.to_dict() for b in books]}
        elif cmd == "books":
            result = {"books": [b.to_dict() for b in library.catalog.list_books()]}
        elif cmd == "members":
            result = {"members": [m.to_dict() for m in library.members.list_members()]}
        elif cmd == "health":
            result = {"status": "ok", "counts": library.repo.counts()}
        elif cmd == "checkout":
            if args.copy:
                loan = library.circulation.checkout(args.member_id, args.copy, on=args.on)
            elif args.isbn:
                loan = library.circulation.checkout_by_isbn(
                    args.member_id, args.isbn, branch_id=args.branch, on=args.on)
            else:
                raise LibraryError("checkout needs --copy or --isbn")
            result = loan.to_dict()
        elif cmd == "return":
            if args.loan:
                loan, fine = library.circulation.return_loan(args.loan, on=args.on)
            elif args.copy_id:
                loan, fine = library.circulation.return_copy(args.copy_id, on=args.on)
            else:
                raise LibraryError("return needs a copy id or --loan")
            result = {"loan": loan.to_dict(), "fine": fine.to_dict() if fine else None}
        elif cmd == "renew":
            result = library.circulation.renew(args.loan_id, on=args.on).to_dict()
        elif cmd == "reserve":
            reservation = library.reservations.place(args.member_id, args.isbn, on=args.on)
            result = {**reservation.to_dict(),
                      "position": library.reservations.position(reservation.reservation_id)}
        elif cmd == "cancel-reservation":
            result = library.reservations.cancel(args.reservation_id, on=args.on).to_dict()
        elif cmd == "pay":
            result = library.fines.pay_amount(args.member_id, args.amount, on=args.on)
        elif cmd == "balance":
            library.members.get_member(args.member_id)
            result = {"member_id": args.member_id,
                      "balance": library.fines.balance(args.member_id)}
        elif cmd == "statement":
            result = library.reporting.member_statement(args.member_id, on=args.on)
        elif cmd == "recommend":
            result = {"recommendations": library.analytics.recommend(
                args.member_id, limit=args.limit)}
        elif cmd == "notifications":
            notes = library.notifications.inbox(args.member_id, unread_only=args.unread)
            result = {"notifications": [n.to_dict() for n in notes]}
        elif cmd == "report":
            result = _report(library, args)
        elif cmd == "audit":
            events = library.audit.query(kind=args.kind, subject=args.subject)
            result = {"events": [e.to_dict() for e in events],
                      "summary": library.audit.summary()}
        elif cmd == "export-books":
            sys.stdout.write(library.import_export.export_books_csv())
            return 0
        elif cmd == "import-books":
            with open(args.path, encoding="utf-8") as handle:
                result = library.import_export.import_books_csv(handle.read())
        elif cmd == "api":
            status, body = library.handle(args.method, args.route, json.loads(args.payload))
            _emit({"status": status, "body": body})
            if status < 400 and args.method.upper() not in ("GET",):
                library.save(args.db)
            return 0 if status < 400 else 1
        elif cmd == "maintenance":
            if args.kind == "expire-holds":
                result = {"expired": library.reservations.expire_ready(on=args.on)}
            elif args.kind == "expire-memberships":
                result = {"expired": library.members.expire_overdue_memberships(on=args.on)}
            else:
                result = {"sent": library.circulation.send_due_reminders(on=args.on)}
        else:  # pragma: no cover - argparse restricts choices
            raise LibraryError(f"unknown command {cmd}")
    except LibraryError as exc:
        print(json.dumps(exc.to_dict(), indent=2), file=sys.stderr)
        return 2
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": "io_error", "message": str(exc)}), file=sys.stderr)
        return 2
    if cmd not in READ_ONLY:
        library.save(args.db)
    _emit(result)
    return 0


def _report(library, args):
    if args.kind == "summary":
        return library.reporting.summary(on=args.on)
    if args.kind == "overdue":
        return {"overdue": library.reporting.overdue_report(on=args.on)}
    if args.kind == "top-books":
        return {"top_books": library.reporting.top_books()}
    if args.kind == "top-members":
        return {"top_members": library.reporting.top_members()}
    if args.kind == "genres":
        return {"genres": library.reporting.genre_report()}
    if args.kind == "branches":
        return {"branches": library.reporting.branch_report()}
    if args.kind == "inventory":
        return library.reporting.inventory_health()
    return {"demand": library.analytics.demand_forecast()}


def main(argv=None):
    return run(argv)


if __name__ == "__main__":
    raise SystemExit(main())
