import unittest
from datetime import timedelta

from tests.helpers import DAY, isbn, make_library


class TestReporting(unittest.TestCase):
    def setUp(self):
        self.lib, self.books, self.copies, self.members = make_library()
        self.ada, self.ben, self.cleo = self.members
        self.lib.circulation.checkout_by_isbn(self.ada.member_id, self.books[0].isbn, on=DAY)
        self.lib.circulation.checkout_by_isbn(self.ada.member_id, self.books[1].isbn, on=DAY)
        self.lib.circulation.checkout_by_isbn(self.ben.member_id, self.books[0].isbn, on=DAY)

    def test_summary_counts(self):
        summary = self.lib.reporting.summary(on=DAY)
        self.assertEqual(summary["titles"], 3)
        self.assertEqual(summary["loans_active"], 3)
        self.assertEqual(summary["copies_available"], 3)
        self.assertEqual(summary["members_active"], 3)

    def test_overdue_report_projection(self):
        # Ada (standard, 14-day loans) is overdue; Ben (premium, 28 days) is not.
        rows = self.lib.reporting.overdue_report(on=DAY + timedelta(days=20))
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["projected_fine"] == 2.0 for r in rows))

    def test_top_books(self):
        top = self.lib.reporting.top_books(limit=2)
        self.assertEqual(top[0]["isbn"], self.books[0].isbn)
        self.assertEqual(top[0]["loans"], 2)

    def test_genre_and_branch_reports(self):
        genres = {r["genre"]: r for r in self.lib.reporting.genre_report()}
        self.assertEqual(genres["science-fiction"]["loans"], 2)
        branches = {r["branch_id"]: r for r in self.lib.reporting.branch_report()}
        self.assertEqual(branches["central"]["copies"], 3)
        self.assertIsNotNone(branches["central"]["utilisation"])

    def test_member_statement(self):
        statement = self.lib.reporting.member_statement(self.ada.member_id, on=DAY)
        self.assertEqual(statement["total_loans"], 2)
        self.assertEqual(len(statement["active_loans"]), 2)
        self.assertEqual(statement["fine_balance"], 0.0)

    def test_inventory_health_never_loaned(self):
        health = self.lib.reporting.inventory_health()
        self.assertEqual(health["titles_never_loaned"], [self.books[2].isbn])

    def test_circulation_by_month(self):
        rows = self.lib.reporting.circulation_by_month()
        self.assertEqual(rows, [{"month": "2026-01", "loans": 3}])


class TestAnalytics(unittest.TestCase):
    def setUp(self):
        self.lib, self.books, self.copies, self.members = make_library()
        self.ada = self.members[0]
        extra = self.lib.catalog.add_book(isbn(7), "The Dispossessed", "Ursula Le Guin",
                                          genre="science-fiction", published_year=1974,
                                          tags=["classic", "politics"], on=DAY)
        self.lib.inventory.add_copy(extra.isbn, "central", on=DAY)
        self.extra = extra
        loan = self.lib.circulation.checkout_by_isbn(self.ada.member_id, self.books[0].isbn, on=DAY)
        self.lib.circulation.return_loan(loan.loan_id, on=DAY + timedelta(days=7))

    def test_member_profile(self):
        profile = self.lib.analytics.member_profile(self.ada.member_id, on=DAY)
        self.assertEqual(profile["total_loans"], 1)
        self.assertEqual(profile["average_loan_days"], 7.0)
        self.assertEqual(profile["favourite_authors"][0][0], "Ursula Le Guin")

    def test_recommendations_exclude_read_and_explain(self):
        recs = self.lib.analytics.recommend(self.ada.member_id, limit=5)
        isbns = [r["isbn"] for r in recs]
        self.assertNotIn(self.books[0].isbn, isbns)
        self.assertEqual(recs[0]["isbn"], self.extra.isbn)
        self.assertTrue(recs[0]["reasons"])

    def test_similar_titles(self):
        similar = self.lib.analytics.similar_titles(self.books[0].isbn)
        self.assertEqual(similar[0]["isbn"], self.extra.isbn)

    def test_demand_forecast_flags_queue(self):
        for member in self.members[:2]:
            self.lib.circulation.checkout_by_isbn(member.member_id, self.books[2].isbn, on=DAY)
        self.lib.reservations.place(self.members[2].member_id, self.books[2].isbn, on=DAY)
        rows = {r["isbn"]: r for r in self.lib.analytics.demand_forecast()}
        self.assertTrue(rows[self.books[2].isbn]["suggest_more_copies"])


class TestNotificationsAudit(unittest.TestCase):
    def setUp(self):
        self.lib, self.books, self.copies, self.members = make_library()
        self.ada = self.members[0]

    def test_inbox_mark_read(self):
        self.assertEqual(self.lib.notifications.unread_count(self.ada.member_id), 1)
        note = self.lib.notifications.inbox(self.ada.member_id)[0]
        self.lib.notifications.mark_read(note.notification_id)
        self.assertEqual(self.lib.notifications.unread_count(self.ada.member_id), 0)

    def test_custom_notification(self):
        note = self.lib.notifications.send_custom(self.ada.member_id, "Reading club Friday", on=DAY)
        self.assertEqual(note.kind, "custom")

    def test_audit_trail_records_events(self):
        self.lib.circulation.checkout_by_isbn(self.ada.member_id, self.books[0].isbn, on=DAY)
        kinds = [e.kind for e in self.lib.audit.query()]
        self.assertIn("checkout", kinds)
        self.assertIn("book_added", kinds)
        self.assertGreater(self.lib.audit.summary()["member_registered"], 0)


if __name__ == "__main__":
    unittest.main()
