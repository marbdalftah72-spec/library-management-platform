import unittest
from datetime import date

from library_platform import Library
from library_platform.errors import ConflictError, NotFoundError, ValidationError
from library_platform.policies import Policy
from library_platform.validation import normalize_isbn, validate_email

from tests.helpers import DAY, isbn, make_library


class TestValidation(unittest.TestCase):
    def test_isbn13_accepted_with_hyphens(self):
        self.assertEqual(normalize_isbn("978-0-306-40615-7"), "9780306406157")

    def test_isbn10_converted_to_isbn13(self):
        self.assertEqual(normalize_isbn("0-306-40615-2"), "9780306406157")

    def test_bad_isbn_checksum_rejected(self):
        with self.assertRaises(ValidationError):
            normalize_isbn("9780306406158")

    def test_short_isbn_rejected(self):
        with self.assertRaises(ValidationError):
            normalize_isbn("12345")

    def test_email_validation(self):
        self.assertEqual(validate_email("  ADA@Example.ORG "), "ada@example.org")
        with self.assertRaises(ValidationError):
            validate_email("not-an-email")

    def test_policy_fine_grace_and_cap(self):
        policy = Policy()
        self.assertEqual(policy.fine_for_overdue(2), 0.0)      # inside grace
        self.assertEqual(policy.fine_for_overdue(5), 1.5)      # 3 billable days
        self.assertEqual(policy.fine_for_overdue(1000), 25.0)  # capped

    def test_policy_tiers(self):
        policy = Policy()
        self.assertEqual(policy.for_tier("standard"), (5, 14))
        self.assertEqual(policy.for_tier("premium"), (12, 28))
        self.assertEqual(policy.for_tier("staff"), (25, 60))

    def test_invalid_policy_rejected(self):
        with self.assertRaises(ValidationError):
            Policy(loan_days=0).validate()


class TestCatalog(unittest.TestCase):
    def setUp(self):
        self.lib, self.books, self.copies, self.members = make_library()

    def test_add_and_get_book(self):
        book = self.lib.catalog.get_book(self.books[0].isbn)
        self.assertEqual(book.title, "The Left Hand of Darkness")

    def test_duplicate_isbn_conflict(self):
        with self.assertRaises(ConflictError):
            self.lib.catalog.add_book(self.books[0].isbn, "Copy", "Someone", on=DAY)

    def test_empty_title_rejected(self):
        with self.assertRaises(ValidationError):
            self.lib.catalog.add_book(isbn(9), "  ", "Someone", on=DAY)

    def test_bad_format_rejected(self):
        with self.assertRaises(ValidationError):
            self.lib.catalog.add_book(isbn(9), "T", "A", format="scroll", on=DAY)

    def test_future_year_rejected(self):
        with self.assertRaises(ValidationError):
            self.lib.catalog.add_book(isbn(9), "T", "A", published_year=2999, on=DAY)

    def test_search_by_author_token(self):
        results = self.lib.catalog.search("le guin")
        self.assertEqual(len(results), 2)

    def test_search_requires_all_tokens(self):
        self.assertEqual(len(self.lib.catalog.search("wizard earthsea")), 1)
        self.assertEqual(len(self.lib.catalog.search("wizard persia")), 0)

    def test_search_filters(self):
        self.assertEqual(len(self.lib.catalog.search("", genre="fantasy")), 1)
        self.assertEqual(len(self.lib.catalog.search("", tag="classic")), 2)
        self.assertEqual(len(self.lib.catalog.search("", year_from=2000)), 1)

    def test_search_sort_and_limit(self):
        results = self.lib.catalog.search("", sort="year_desc", limit=2)
        self.assertEqual([b.published_year for b in results], [2020, 1969])

    def test_availability_counts(self):
        avail = self.lib.catalog.availability(self.books[0].isbn)
        self.assertEqual(avail, {"isbn": self.books[0].isbn, "total": 2,
                                 "available": 2, "by_status": {"available": 2}})

    def test_update_book(self):
        book = self.lib.catalog.update_book(self.books[0].isbn, genre="Sci-Fi", pages=320)
        self.assertEqual((book.genre, book.pages), ("sci-fi", 320))

    def test_update_unknown_field_rejected(self):
        with self.assertRaises(ValidationError):
            self.lib.catalog.update_book(self.books[0].isbn, rating=5)

    def test_remove_book_with_copies_conflict(self):
        with self.assertRaises(ConflictError):
            self.lib.catalog.remove_book(self.books[0].isbn)

    def test_remove_book_without_copies(self):
        book = self.lib.catalog.add_book(isbn(20), "Ephemeral", "Anon", on=DAY)
        self.lib.catalog.remove_book(book.isbn)
        with self.assertRaises(NotFoundError):
            self.lib.catalog.get_book(book.isbn)

    def test_genres_and_authors(self):
        self.assertEqual(self.lib.catalog.genres()["fantasy"], 1)
        self.assertEqual(self.lib.catalog.authors()["Ursula Le Guin"], 2)


class TestInventoryMembers(unittest.TestCase):
    def setUp(self):
        self.lib, self.books, self.copies, self.members = make_library()

    def test_duplicate_branch_conflict(self):
        with self.assertRaises(ConflictError):
            self.lib.inventory.add_branch("central", "Again")

    def test_copy_for_unknown_book(self):
        with self.assertRaises(NotFoundError):
            self.lib.inventory.add_copy(isbn(99), "central")

    def test_transfer_copy(self):
        copy = self.copies[0]
        self.lib.inventory.transfer_copy(copy.copy_id, "north")
        self.assertEqual(self.lib.inventory.get_copy(copy.copy_id).branch_id, "north")

    def test_transfer_same_branch_conflict(self):
        with self.assertRaises(ConflictError):
            self.lib.inventory.transfer_copy(self.copies[0].copy_id, "central")

    def test_manual_loaned_status_refused(self):
        with self.assertRaises(ValidationError):
            self.lib.inventory.set_copy_status(self.copies[0].copy_id, "loaned")

    def test_branch_stock(self):
        stock = self.lib.inventory.branch_stock("central")
        self.assertEqual((stock["copies"], stock["titles"]), (3, 3))

    def test_register_duplicate_email(self):
        with self.assertRaises(ConflictError):
            self.lib.members.register("Ada Two", "ada@example.org", on=DAY)

    def test_membership_expiry_date(self):
        member = self.members[0]
        self.assertEqual(member.expires_on, "2027-01-05")

    def test_welcome_notification_sent(self):
        notes = self.lib.notifications.inbox(self.members[0].member_id)
        self.assertEqual(notes[0].kind, "welcome")

    def test_suspend_and_reactivate(self):
        member = self.members[0]
        self.lib.members.suspend(member.member_id)
        with self.assertRaises(ConflictError):
            self.lib.members.suspend(member.member_id)
        self.lib.members.reactivate(member.member_id)
        self.assertEqual(member.status, "active")

    def test_expire_memberships_sweep(self):
        expired = self.lib.members.expire_overdue_memberships(on=date(2027, 2, 1))
        self.assertEqual(len(expired), 3)

    def test_renew_membership_extends_from_expiry(self):
        member = self.members[0]
        self.lib.members.renew_membership(member.member_id, days=30, on=DAY)
        self.assertEqual(member.expires_on, "2027-02-04")

    def test_find_by_email(self):
        found = self.lib.members.find_by_email("BEN@example.org")
        self.assertEqual(found.name, "Ben Booker")


if __name__ == "__main__":
    unittest.main()
