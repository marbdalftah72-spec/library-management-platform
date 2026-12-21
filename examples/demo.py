"""Tour of the Library Management Platform.

Run from the project root:

    PYTHONPATH=src python3 examples/demo.py
"""
import json
from datetime import date, timedelta

from library_platform import Library, seed_demo


def show(title, data):
    print(f"\n== {title} ==")
    print(json.dumps(data, indent=2, default=str))


def main():
    today = date(2026, 12, 20)
    library = Library()
    seeded = seed_demo(library, on=today)
    show("Seeded summary", seeded["summary"])

    status, body = library.handle("GET", "/books", {"query": "austen"})
    show(f"Search 'austen' (HTTP {status})", [b["title"] for b in body["books"]])

    # Ada borrows another copy of Frankenstein.
    frankenstein = seeded["books"][4]
    status, loan = library.handle(
        "POST", "/loans",
        {"member_id": "MBR-000001", "isbn": frankenstein, "on": today.isoformat()})
    show("Ada's loan", loan)

    # Ben's Moby Dick loan is overdue; returning it assesses a fine.
    # (Cleo already holds a ready reservation for another copy.)
    overdue = library.reporting.overdue_report(on=today)
    show("Overdue report", overdue)
    ben_loan = library.circulation.loans_for_member("MBR-000002", active_only=True)[0]
    returned, fine = library.circulation.return_loan(ben_loan.loan_id, on=today)
    show("Ben's return fine", fine.to_dict() if fine else None)
    show("Cleo's inbox", [n.message for n in library.notifications.inbox("MBR-000003")])

    # Ben pays the fine off.
    receipt = library.fines.pay_amount("MBR-000002", fine.amount, on=today)
    show("Payment receipt", receipt)

    show("Recommendations for Ada", library.analytics.recommend("MBR-000001", limit=3))
    show("Demand forecast", library.analytics.demand_forecast()[:3])
    show("Branch report", library.reporting.branch_report())
    show("Audit summary", library.audit.summary())

    # Persistence round-trip.
    library.save("/tmp/library-demo.json")
    restored = Library.open("/tmp/library-demo.json")
    show("Restored counts", restored.repo.counts())
    print("\nDemo complete. Database written to /tmp/library-demo.json")


if __name__ == "__main__":
    main()
