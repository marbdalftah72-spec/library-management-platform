"""Deterministic demo data: classic titles, three branches, sample activity.

ISBNs are generated with correct check digits from a fixed base so the demo
always passes catalog validation without depending on external data.
"""
from __future__ import annotations

from datetime import date, timedelta


def _isbn13(sequence):
    core = f"978000000{sequence:03d}"[:12]
    total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(core))
    return core + str((10 - total % 10) % 10)


DEMO_BOOKS = [
    ("Pride and Prejudice", "Jane Austen", "romance", 1813, ["classic", "society"]),
    ("Emma", "Jane Austen", "romance", 1815, ["classic", "society"]),
    ("Jane Eyre", "Charlotte Bronte", "gothic", 1847, ["classic", "coming-of-age"]),
    ("Wuthering Heights", "Emily Bronte", "gothic", 1847, ["classic", "moors"]),
    ("Frankenstein", "Mary Shelley", "science-fiction", 1818, ["classic", "monster"]),
    ("Dracula", "Bram Stoker", "horror", 1897, ["classic", "vampire"]),
    ("Moby Dick", "Herman Melville", "adventure", 1851, ["classic", "sea"]),
    ("Great Expectations", "Charles Dickens", "classic", 1861, ["classic", "society"]),
    ("A Tale of Two Cities", "Charles Dickens", "historical", 1859, ["classic", "revolution"]),
    ("The Odyssey", "Homer", "epic", 1614, ["classic", "mythology", "sea"]),
    ("Meditations", "Marcus Aurelius", "philosophy", 1800, ["stoicism", "classic"]),
    ("The Art of War", "Sun Tzu", "philosophy", 1910, ["strategy", "classic"]),
]


def seed_demo(library, *, on=None):
    """Populate an empty library. Returns a summary dict of what was created."""
    on = on or date.today()
    if library.repo.counts()["books"]:
        from .errors import ConflictError
        raise ConflictError("demo seed requires an empty catalog")
    branches = [
        library.inventory.add_branch("central", "Central Library", city="Springfield",
                                     capacity=5000, on=on),
        library.inventory.add_branch("north", "North Branch", city="Springfield",
                                     capacity=1500, on=on),
        library.inventory.add_branch("riverside", "Riverside Branch", city="Riverton",
                                     capacity=2000, on=on),
    ]
    books = []
    for index, (title, author, genre, year, tags) in enumerate(DEMO_BOOKS, start=1):
        book = library.catalog.add_book(
            _isbn13(index), title, author, genre=genre, published_year=year,
            publisher="Classic Press", pages=250 + index * 17, tags=tags,
            description=f"A classic work: {title} by {author}.", on=on)
        books.append(book)
        for copy_no in range(1, 4):
            branch = branches[(index + copy_no) % len(branches)]
            library.inventory.add_copy(book.isbn, branch.branch_id,
                                       shelf=f"{genre[:3].upper()}-{index:02d}",
                                       on=on)
    members = [
        library.members.register("Ada Reader", "ada@example.org", tier="premium",
                                 home_branch_id="central", on=on - timedelta(days=90)),
        library.members.register("Ben Booker", "ben@example.org",
                                 home_branch_id="north", on=on - timedelta(days=60)),
        library.members.register("Cleo Chapter", "cleo@example.org",
                                 home_branch_id="riverside", on=on - timedelta(days=30)),
        library.members.register("Dan Dewey", "dan@example.org", tier="staff",
                                 home_branch_id="central", on=on - timedelta(days=120)),
    ]
    # Sample activity: one returned loan, one current, one overdue.
    loan1 = library.circulation.checkout_by_isbn(
        members[0].member_id, books[0].isbn, on=on - timedelta(days=40))
    library.circulation.return_loan(loan1.loan_id, on=on - timedelta(days=30))
    library.circulation.checkout_by_isbn(
        members[0].member_id, books[4].isbn, on=on - timedelta(days=5))
    library.circulation.checkout_by_isbn(
        members[1].member_id, books[6].isbn, on=on - timedelta(days=25))
    library.reservations.place(members[2].member_id, books[6].isbn, on=on - timedelta(days=2))
    return {
        "branches": [b.branch_id for b in branches],
        "books": [b.isbn for b in books],
        "members": [m.member_id for m in members],
        "summary": library.reporting.summary(on=on),
    }
