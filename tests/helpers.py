"""Shared fixtures for the test suite (fixed dates = deterministic tests)."""
from datetime import date

from library_platform import Library

DAY = date(2026, 1, 5)


def isbn(sequence):
    core = f"978111111{sequence:03d}"[:12]
    total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(core))
    return core + str((10 - total % 10) % 10)


def make_library(policy=None):
    """Library with 2 branches, 3 titles x2 copies, 3 members."""
    lib = Library(policy=policy)
    lib.inventory.add_branch("central", "Central", city="Springfield", capacity=1000, on=DAY)
    lib.inventory.add_branch("north", "North", city="Springfield", capacity=500, on=DAY)
    books = [
        lib.catalog.add_book(isbn(1), "The Left Hand of Darkness", "Ursula Le Guin",
                             genre="science-fiction", published_year=1969,
                             tags=["classic", "winter"], pages=304, on=DAY),
        lib.catalog.add_book(isbn(2), "A Wizard of Earthsea", "Ursula Le Guin",
                             genre="fantasy", published_year=1968,
                             tags=["classic", "magic"], pages=183, on=DAY),
        lib.catalog.add_book(isbn(3), "The Making of Prince of Persia", "Jordan Mechner",
                             genre="memoir", published_year=2020,
                             tags=["games"], pages=320, on=DAY),
    ]
    copies = []
    for book in books:
        copies.append(lib.inventory.add_copy(book.isbn, "central", on=DAY))
        copies.append(lib.inventory.add_copy(book.isbn, "north", on=DAY))
    members = [
        lib.members.register("Ada Reader", "ada@example.org", on=DAY),
        lib.members.register("Ben Booker", "ben@example.org", tier="premium", on=DAY),
        lib.members.register("Cleo Chapter", "cleo@example.org", on=DAY),
    ]
    return lib, books, copies, members
