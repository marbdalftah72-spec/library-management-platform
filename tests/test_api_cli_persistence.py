import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date

from library_platform import Library, seed_demo
from library_platform.cli import run
from library_platform.errors import PersistenceError
from library_platform.repository import Repository

from tests.helpers import DAY, isbn, make_library


class TestApi(unittest.TestCase):
    def setUp(self):
        self.lib, self.books, self.copies, self.members = make_library()
        self.ada = self.members[0]

    def test_health_and_summary(self):
        status, body = self.lib.handle("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(body["counts"]["books"], 3)
        status, body = self.lib.handle("GET", "/summary", {"on": "2026-01-05"})
        self.assertEqual(body["titles"], 3)

    def test_create_and_fetch_book(self):
        status, body = self.lib.handle("POST", "/books", {
            "isbn": isbn(30), "title": "New Title", "author": "New Author", "on": "2026-01-05"})
        self.assertEqual(status, 201)
        status, body = self.lib.handle("GET", f"/books/{isbn(30)}")
        self.assertEqual(body["title"], "New Title")

    def test_validation_error_shape(self):
        status, body = self.lib.handle("POST", "/books", {
            "isbn": "bad", "title": "T", "author": "A"})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"], "validation_error")

    def test_not_found_route(self):
        status, body = self.lib.handle("GET", "/nope")
        self.assertEqual(status, 404)

    def test_conflict_status(self):
        status, _ = self.lib.handle("POST", "/branches",
                                    {"branch_id": "central", "name": "Again"})
        self.assertEqual(status, 409)

    def test_loan_lifecycle_via_api(self):
        status, loan = self.lib.handle("POST", "/loans", {
            "member_id": self.ada.member_id, "isbn": self.books[0].isbn, "on": "2026-01-05"})
        self.assertEqual(status, 201)
        status, body = self.lib.handle("POST", f"/loans/{loan['loan_id']}/return",
                                       {"on": "2026-01-30"})
        self.assertEqual(status, 200)
        self.assertIsNotNone(body["fine"])
        status, body = self.lib.handle("POST", f"/fines/{body['fine']['fine_id']}/pay",
                                       {"on": "2026-01-30"})
        self.assertEqual(body["status"], "paid")

    def test_member_views_via_api(self):
        for view in ("statement", "recommendations", "profile", "notifications", "loans", "fines"):
            status, _ = self.lib.handle("GET", f"/members/{self.ada.member_id}/{view}",
                                        {"on": "2026-01-05"})
            self.assertEqual(status, 200, view)

    def test_reports_and_maintenance_via_api(self):
        for route in ("/reports/top-books", "/reports/genres", "/reports/branches",
                      "/reports/inventory", "/analytics/demand", "/audit", "/policy"):
            status, _ = self.lib.handle("GET", route)
            self.assertEqual(status, 200, route)
        status, body = self.lib.handle("POST", "/maintenance/reminders", {"on": "2026-01-05"})
        self.assertEqual(status, 200)


class TestPersistenceImportExport(unittest.TestCase):
    def setUp(self):
        self.lib, self.books, self.copies, self.members = make_library()

    def test_json_round_trip_preserves_state_and_counters(self):
        self.lib.circulation.checkout_by_isbn(self.members[0].member_id, self.books[0].isbn, on=DAY)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "db.json")
            self.lib.save(path)
            restored = Library.open(path)
            self.assertEqual(restored.repo.counts(), self.lib.repo.counts())
            member = restored.members.register("New Person", "new@example.org", on=DAY)
            self.assertEqual(member.member_id, "MBR-000004")  # counter continued

    def test_load_missing_file_raises(self):
        with self.assertRaises(PersistenceError):
            Repository.load("/nonexistent/definitely/missing.json")

    def test_load_corrupt_file_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "bad.json")
            with open(path, "w") as handle:
                handle.write("{not json")
            with self.assertRaises(PersistenceError):
                Repository.load(path)

    def test_export_books_csv(self):
        text = self.lib.import_export.export_books_csv()
        self.assertIn("isbn,title,author", text)
        self.assertIn("A Wizard of Earthsea", text)

    def test_import_books_csv_row_tolerant(self):
        text = (
            "isbn,title,author,genre,published_year\n"
            f"{isbn(40)},Imported One,Author One,fiction,2001\n"
            "bad-isbn,Broken,Author Two,fiction,2002\n"
            f"{isbn(41)},Imported Two,Author Three,fiction,2003\n"
        )
        result = self.lib.import_export.import_books_csv(text, on=DAY)
        self.assertEqual(len(result["imported"]), 2)
        self.assertEqual(len(result["errors"]), 1)
        self.assertEqual(result["errors"][0]["line"], 3)

    def test_import_members_csv(self):
        text = "name,email,tier\nEve Example,eve@example.org,premium\nBad Row,not-email,standard\n"
        result = self.lib.import_export.import_members_csv(text, on=DAY)
        self.assertEqual(len(result["imported"]), 1)
        self.assertEqual(len(result["errors"]), 1)

    def test_import_books_json(self):
        payload = json.dumps([{"isbn": isbn(50), "title": "JSON Book", "author": "J"}])
        result = self.lib.import_export.import_books_json(payload, on=DAY)
        self.assertEqual(result["imported"], [isbn(50)])


class TestCliAndSeed(unittest.TestCase):
    def _run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = run(argv)
        return code, out.getvalue(), err.getvalue()

    def test_seed_demo(self):
        lib = Library()
        result = seed_demo(lib, on=date(2026, 12, 20))
        self.assertEqual(result["summary"]["titles"], 12)
        self.assertEqual(result["summary"]["loans_overdue"], 1)

    def test_cli_demo_search_report_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "library.json")
            code, out, _ = self._run_cli(["--db", db, "demo", "--on", "2026-12-20"])
            self.assertEqual(code, 0)
            code, out, _ = self._run_cli(["--db", db, "search", "austen"])
            self.assertEqual(json.loads(out)["count"], 2)
            code, out, _ = self._run_cli(["--db", db, "report", "summary", "--on", "2026-12-20"])
            self.assertEqual(json.loads(out)["members"], 4)

    def test_cli_checkout_return_and_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "library.json")
            self._run_cli(["--db", db, "demo", "--on", "2026-12-20"])
            code, out, _ = self._run_cli(["--db", db, "books"])
            book_isbn = json.loads(out)["books"][0]["isbn"]
            code, out, _ = self._run_cli(
                ["--db", db, "checkout", "MBR-000003", "--isbn", book_isbn, "--on", "2026-12-20"])
            self.assertEqual(code, 0)
            loan = json.loads(out)
            code, out, _ = self._run_cli(
                ["--db", db, "return", "--loan", loan["loan_id"], "--on", "2026-12-22"])
            self.assertEqual(json.loads(out)["loan"]["status"], "returned")
            code, _, err = self._run_cli(
                ["--db", db, "checkout", "MBR-999999", "--isbn", book_isbn])
            self.assertEqual(code, 2)
            self.assertIn("not_found", err)

    def test_cli_api_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "library.json")
            self._run_cli(["--db", db, "demo", "--on", "2026-12-20"])
            code, out, _ = self._run_cli(["--db", db, "api", "GET", "/summary",
                                          '{"on": "2026-12-20"}'])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["body"]["titles"], 12)


if __name__ == "__main__":
    unittest.main()
