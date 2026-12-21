import unittest
from datetime import timedelta

from library_platform.errors import CirculationError, NotFoundError
from library_platform.policies import Policy

from tests.helpers import DAY, make_library


class TestCirculation(unittest.TestCase):
    def setUp(self):
        self.lib, self.books, self.copies, self.members = make_library()
        self.ada, self.ben, self.cleo = self.members

    def test_checkout_sets_due_date_by_tier(self):
        loan = self.lib.circulation.checkout(self.ada.member_id, self.copies[0].copy_id, on=DAY)
        self.assertEqual(loan.due_on, (DAY + timedelta(days=14)).isoformat())
        premium = self.lib.circulation.checkout(self.ben.member_id, self.copies[2].copy_id, on=DAY)
        self.assertEqual(premium.due_on, (DAY + timedelta(days=28)).isoformat())

    def test_checkout_marks_copy_loaned(self):
        self.lib.circulation.checkout(self.ada.member_id, self.copies[0].copy_id, on=DAY)
        self.assertEqual(self.copies[0].status, "loaned")

    def test_double_checkout_refused(self):
        self.lib.circulation.checkout(self.ada.member_id, self.copies[0].copy_id, on=DAY)
        with self.assertRaises(CirculationError):
            self.lib.circulation.checkout(self.ben.member_id, self.copies[0].copy_id, on=DAY)

    def test_checkout_unknown_member_and_copy(self):
        with self.assertRaises(NotFoundError):
            self.lib.circulation.checkout("MBR-999999", self.copies[0].copy_id, on=DAY)
        with self.assertRaises(NotFoundError):
            self.lib.circulation.checkout(self.ada.member_id, "CPY-999999", on=DAY)

    def test_suspended_member_cannot_borrow(self):
        self.lib.members.suspend(self.ada.member_id)
        with self.assertRaises(CirculationError):
            self.lib.circulation.checkout(self.ada.member_id, self.copies[0].copy_id, on=DAY)

    def test_loan_limit_enforced(self):
        lib, books, copies, members = make_library(policy=Policy(max_loans=1))
        lib.circulation.checkout(members[0].member_id, copies[0].copy_id, on=DAY)
        with self.assertRaises(CirculationError):
            lib.circulation.checkout(members[0].member_id, copies[2].copy_id, on=DAY)

    def test_checkout_by_isbn_picks_available_copy(self):
        loan = self.lib.circulation.checkout_by_isbn(
            self.ada.member_id, self.books[1].isbn, branch_id="north", on=DAY)
        copy = self.lib.inventory.get_copy(loan.copy_id)
        self.assertEqual(copy.branch_id, "north")

    def test_checkout_by_isbn_none_available(self):
        for member in (self.ada, self.ben):
            self.lib.circulation.checkout_by_isbn(member.member_id, self.books[0].isbn, on=DAY)
        with self.assertRaises(CirculationError):
            self.lib.circulation.checkout_by_isbn(self.cleo.member_id, self.books[0].isbn, on=DAY)

    def test_return_on_time_no_fine(self):
        loan = self.lib.circulation.checkout(self.ada.member_id, self.copies[0].copy_id, on=DAY)
        returned, fine = self.lib.circulation.return_loan(
            loan.loan_id, on=DAY + timedelta(days=10))
        self.assertEqual(returned.status, "returned")
        self.assertIsNone(fine)
        self.assertEqual(self.copies[0].status, "available")

    def test_return_within_grace_no_fine(self):
        loan = self.lib.circulation.checkout(self.ada.member_id, self.copies[0].copy_id, on=DAY)
        _, fine = self.lib.circulation.return_loan(loan.loan_id, on=DAY + timedelta(days=16))
        self.assertIsNone(fine)

    def test_return_overdue_assesses_fine(self):
        loan = self.lib.circulation.checkout(self.ada.member_id, self.copies[0].copy_id, on=DAY)
        _, fine = self.lib.circulation.return_loan(loan.loan_id, on=DAY + timedelta(days=20))
        # 6 overdue days - 2 grace = 4 * 0.50
        self.assertEqual(fine.amount, 2.0)
        self.assertEqual(self.lib.fines.balance(self.ada.member_id), 2.0)

    def test_return_not_loaned_copy_refused(self):
        with self.assertRaises(CirculationError):
            self.lib.circulation.return_copy(self.copies[0].copy_id, on=DAY)

    def test_double_return_refused(self):
        loan = self.lib.circulation.checkout(self.ada.member_id, self.copies[0].copy_id, on=DAY)
        self.lib.circulation.return_loan(loan.loan_id, on=DAY)
        with self.assertRaises(CirculationError):
            self.lib.circulation.return_loan(loan.loan_id, on=DAY)

    def test_renew_extends_due_date(self):
        loan = self.lib.circulation.checkout(self.ada.member_id, self.copies[0].copy_id, on=DAY)
        renewed = self.lib.circulation.renew(loan.loan_id, on=DAY + timedelta(days=3))
        self.assertEqual(renewed.due_on, (DAY + timedelta(days=28)).isoformat())
        self.assertEqual(renewed.renewals, 1)

    def test_renewal_limit(self):
        loan = self.lib.circulation.checkout(self.ada.member_id, self.copies[0].copy_id, on=DAY)
        self.lib.circulation.renew(loan.loan_id, on=DAY)
        self.lib.circulation.renew(loan.loan_id, on=DAY)
        with self.assertRaises(CirculationError):
            self.lib.circulation.renew(loan.loan_id, on=DAY)

    def test_overdue_and_due_soon_queries(self):
        self.lib.circulation.checkout(self.ada.member_id, self.copies[0].copy_id, on=DAY)
        later = DAY + timedelta(days=20)
        self.assertEqual(len(self.lib.circulation.overdue_loans(on=later)), 1)
        self.assertEqual(len(self.lib.circulation.due_soon(on=DAY + timedelta(days=12))), 1)

    def test_mark_lost_assesses_replacement_fee(self):
        loan = self.lib.circulation.checkout(self.ada.member_id, self.copies[0].copy_id, on=DAY)
        lost, fine = self.lib.circulation.mark_lost(loan.loan_id, on=DAY + timedelta(days=5))
        self.assertEqual(lost.status, "lost")
        self.assertEqual(fine.amount, 40.0)
        self.assertEqual(self.copies[0].status, "lost")

    def test_fine_block_prevents_checkout(self):
        self.lib.fines.assess(self.ada.member_id, 15.0, "damage", on=DAY)
        with self.assertRaises(CirculationError):
            self.lib.circulation.checkout(self.ada.member_id, self.copies[0].copy_id, on=DAY)

    def test_due_reminders_sent(self):
        self.lib.circulation.checkout(self.ada.member_id, self.copies[0].copy_id, on=DAY)
        sent = self.lib.circulation.send_due_reminders(on=DAY + timedelta(days=12))
        self.assertEqual(sent, 1)
        kinds = [n.kind for n in self.lib.notifications.inbox(self.ada.member_id)]
        self.assertIn("due_soon", kinds)


if __name__ == "__main__":
    unittest.main()
