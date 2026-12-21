import unittest
from datetime import timedelta

from library_platform.errors import FineError, ReservationError
from library_platform.policies import Policy

from tests.helpers import DAY, make_library


class TestReservations(unittest.TestCase):
    def setUp(self):
        self.lib, self.books, self.copies, self.members = make_library()
        self.ada, self.ben, self.cleo = self.members

    def _loan_all_copies_of_first_book(self):
        self.lib.circulation.checkout_by_isbn(self.ada.member_id, self.books[0].isbn, on=DAY)
        self.lib.circulation.checkout_by_isbn(self.ben.member_id, self.books[0].isbn, on=DAY)

    def test_reservation_ready_immediately_when_copy_available(self):
        reservation = self.lib.reservations.place(self.ada.member_id, self.books[0].isbn, on=DAY)
        self.assertEqual(reservation.status, "ready")
        copy = self.lib.inventory.get_copy(reservation.copy_id)
        self.assertEqual(copy.status, "reserved")

    def test_reserved_copy_only_for_holder(self):
        reservation = self.lib.reservations.place(self.ada.member_id, self.books[0].isbn, on=DAY)
        from library_platform.errors import CirculationError
        with self.assertRaises(CirculationError):
            self.lib.circulation.checkout(self.ben.member_id, reservation.copy_id, on=DAY)
        loan = self.lib.circulation.checkout(self.ada.member_id, reservation.copy_id, on=DAY)
        self.assertEqual(loan.status, "active")
        self.assertEqual(reservation.status, "fulfilled")

    def test_queue_waits_and_promotes_on_return(self):
        self._loan_all_copies_of_first_book()
        reservation = self.lib.reservations.place(self.cleo.member_id, self.books[0].isbn, on=DAY)
        self.assertEqual(reservation.status, "waiting")
        self.assertEqual(self.lib.reservations.position(reservation.reservation_id), 1)
        loan = self.lib.circulation.loans_for_member(self.ada.member_id, active_only=True)[0]
        self.lib.circulation.return_loan(loan.loan_id, on=DAY + timedelta(days=3))
        self.assertEqual(reservation.status, "ready")
        kinds = [n.kind for n in self.lib.notifications.inbox(self.cleo.member_id)]
        self.assertIn("hold_ready", kinds)

    def test_duplicate_reservation_refused(self):
        self.lib.reservations.place(self.ada.member_id, self.books[0].isbn, on=DAY)
        with self.assertRaises(ReservationError):
            self.lib.reservations.place(self.ada.member_id, self.books[0].isbn, on=DAY)

    def test_reserve_title_on_loan_refused(self):
        self.lib.circulation.checkout_by_isbn(self.ada.member_id, self.books[0].isbn, on=DAY)
        with self.assertRaises(ReservationError):
            self.lib.reservations.place(self.ada.member_id, self.books[0].isbn, on=DAY)

    def test_reservation_limit(self):
        lib, books, copies, members = make_library(policy=Policy(max_reservations=1))
        lib.reservations.place(members[0].member_id, books[0].isbn, on=DAY)
        with self.assertRaises(ReservationError):
            lib.reservations.place(members[0].member_id, books[1].isbn, on=DAY)

    def test_cancel_ready_reservation_frees_copy(self):
        reservation = self.lib.reservations.place(self.ada.member_id, self.books[0].isbn, on=DAY)
        copy_id = reservation.copy_id
        self.lib.reservations.cancel(reservation.reservation_id, on=DAY)
        self.assertEqual(self.lib.inventory.get_copy(copy_id).status, "available")

    def test_cancel_promotes_next_in_queue(self):
        self._loan_all_copies_of_first_book()
        first = self.lib.reservations.place(self.cleo.member_id, self.books[0].isbn, on=DAY)
        extra = self.lib.members.register("Dan Dewey", "dan@example.org", on=DAY)
        second = self.lib.reservations.place(extra.member_id, self.books[0].isbn, on=DAY)
        loan = self.lib.circulation.loans_for_member(self.ada.member_id, active_only=True)[0]
        self.lib.circulation.return_loan(loan.loan_id, on=DAY + timedelta(days=2))
        self.assertEqual(first.status, "ready")
        self.lib.reservations.cancel(first.reservation_id, on=DAY + timedelta(days=3))
        self.assertEqual(second.status, "ready")

    def test_expire_ready_hold(self):
        reservation = self.lib.reservations.place(self.ada.member_id, self.books[0].isbn, on=DAY)
        expired = self.lib.reservations.expire_ready(on=DAY + timedelta(days=10))
        self.assertEqual(expired, [reservation.reservation_id])
        self.assertEqual(reservation.status, "expired")

    def test_renew_blocked_by_waiting_reservation(self):
        self._loan_all_copies_of_first_book()
        self.lib.reservations.place(self.cleo.member_id, self.books[0].isbn, on=DAY)
        loan = self.lib.circulation.loans_for_member(self.ada.member_id, active_only=True)[0]
        from library_platform.errors import CirculationError
        with self.assertRaises(CirculationError):
            self.lib.circulation.renew(loan.loan_id, on=DAY)


class TestFines(unittest.TestCase):
    def setUp(self):
        self.lib, self.books, self.copies, self.members = make_library()
        self.ada = self.members[0]

    def test_assess_and_balance(self):
        self.lib.fines.assess(self.ada.member_id, 3.5, "damage", on=DAY)
        self.lib.fines.assess(self.ada.member_id, 1.5, "late", on=DAY)
        self.assertEqual(self.lib.fines.balance(self.ada.member_id), 5.0)

    def test_pay_fine(self):
        fine = self.lib.fines.assess(self.ada.member_id, 3.5, "damage", on=DAY)
        self.lib.fines.pay_fine(fine.fine_id, on=DAY)
        self.assertEqual(self.lib.fines.balance(self.ada.member_id), 0.0)
        self.assertEqual(self.lib.fines.total_collected(), 3.5)

    def test_pay_settled_fine_refused(self):
        fine = self.lib.fines.assess(self.ada.member_id, 3.5, "damage", on=DAY)
        self.lib.fines.pay_fine(fine.fine_id, on=DAY)
        with self.assertRaises(FineError):
            self.lib.fines.pay_fine(fine.fine_id, on=DAY)

    def test_pay_amount_allocates_oldest_first_partial(self):
        first = self.lib.fines.assess(self.ada.member_id, 4.0, "one", on=DAY)
        second = self.lib.fines.assess(self.ada.member_id, 6.0, "two", on=DAY)
        receipt = self.lib.fines.pay_amount(self.ada.member_id, 7.0, on=DAY)
        self.assertEqual(receipt["settled"], [first.fine_id])
        self.assertEqual(receipt["balance"], 3.0)
        self.assertEqual(second.amount, 3.0)

    def test_overpayment_refused(self):
        self.lib.fines.assess(self.ada.member_id, 4.0, "one", on=DAY)
        with self.assertRaises(FineError):
            self.lib.fines.pay_amount(self.ada.member_id, 5.0, on=DAY)

    def test_waive_fine(self):
        fine = self.lib.fines.assess(self.ada.member_id, 4.0, "one", on=DAY)
        self.lib.fines.waive_fine(fine.fine_id, reason="goodwill", on=DAY)
        self.assertEqual(self.lib.fines.balance(self.ada.member_id), 0.0)

    def test_zero_fine_rejected(self):
        from library_platform.errors import ValidationError
        with self.assertRaises(ValidationError):
            self.lib.fines.assess(self.ada.member_id, 0, "nothing", on=DAY)


if __name__ == "__main__":
    unittest.main()
