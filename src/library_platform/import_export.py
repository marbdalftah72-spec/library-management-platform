"""Import/export subsystem: CSV and JSON interchange for catalog & members.

Imports are row-tolerant: valid rows land, invalid rows are reported with
their line number instead of aborting the whole file.
"""
from __future__ import annotations

import csv
import io
import json

from .errors import LibraryError, ValidationError

BOOK_FIELDS = ["isbn", "title", "author", "genre", "published_year", "publisher",
               "language", "format", "pages", "tags", "description"]
MEMBER_FIELDS = ["member_id", "name", "email", "tier", "status",
                 "joined_on", "expires_on", "home_branch_id"]


def _to_csv(rows, fields):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: (";".join(row[k]) if isinstance(row.get(k), list) else row.get(k, ""))
                         for k in fields})
    return buffer.getvalue()


class ImportExportService:
    def __init__(self, repo, catalog, members):
        self.repo = repo
        self.catalog = catalog
        self.members = members

    # -- export ---------------------------------------------------------------
    def export_books_csv(self):
        return _to_csv([b.to_dict() for b in self.catalog.list_books()], BOOK_FIELDS)

    def export_members_csv(self):
        return _to_csv([m.to_dict() for m in self.members.list_members()], MEMBER_FIELDS)

    def export_json(self):
        return json.dumps(self.repo.to_dict(), indent=2, sort_keys=True)

    def export_report_csv(self, rows):
        if not rows:
            return ""
        return _to_csv(rows, list(rows[0].keys()))

    # -- import ---------------------------------------------------------------
    def import_books_csv(self, text, *, actor="import", on=None):
        reader = csv.DictReader(io.StringIO(text))
        if reader.fieldnames is None or "isbn" not in reader.fieldnames:
            raise ValidationError("books CSV must have a header including 'isbn'")
        imported, errors = [], []
        for line, row in enumerate(reader, start=2):
            try:
                book = self.catalog.add_book(
                    row.get("isbn", ""), row.get("title", ""), row.get("author", ""),
                    genre=row.get("genre") or "general",
                    published_year=int(row["published_year"]) if row.get("published_year") else 2000,
                    publisher=row.get("publisher") or "",
                    language=row.get("language") or "en",
                    format=row.get("format") or "paperback",
                    pages=int(row["pages"]) if row.get("pages") else 0,
                    tags=[t for t in (row.get("tags") or "").split(";") if t],
                    description=row.get("description") or "",
                    actor=actor, on=on)
                imported.append(book.isbn)
            except (LibraryError, ValueError) as exc:
                errors.append({"line": line, "error": str(exc)})
        return {"imported": imported, "errors": errors}

    def import_members_csv(self, text, *, actor="import", on=None):
        reader = csv.DictReader(io.StringIO(text))
        if reader.fieldnames is None or "email" not in reader.fieldnames:
            raise ValidationError("members CSV must have a header including 'email'")
        imported, errors = [], []
        for line, row in enumerate(reader, start=2):
            try:
                member = self.members.register(
                    row.get("name", ""), row.get("email", ""),
                    member_id=row.get("member_id") or None,
                    tier=row.get("tier") or "standard",
                    home_branch_id=row.get("home_branch_id") or "",
                    on=on, actor=actor)
                imported.append(member.member_id)
            except LibraryError as exc:
                errors.append({"line": line, "error": str(exc)})
        return {"imported": imported, "errors": errors}

    def import_books_json(self, text, *, actor="import", on=None):
        try:
            rows = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"invalid JSON: {exc}") from exc
        if not isinstance(rows, list):
            raise ValidationError("books JSON must be a list of objects")
        imported, errors = [], []
        for index, row in enumerate(rows):
            try:
                if not isinstance(row, dict):
                    raise ValidationError("each book must be an object")
                book = self.catalog.add_book(
                    row.get("isbn", ""), row.get("title", ""), row.get("author", ""),
                    genre=row.get("genre", "general"),
                    published_year=row.get("published_year", 2000),
                    publisher=row.get("publisher", ""),
                    language=row.get("language", "en"),
                    format=row.get("format", "paperback"),
                    pages=row.get("pages", 0),
                    tags=row.get("tags"),
                    description=row.get("description", ""),
                    actor=actor, on=on)
                imported.append(book.isbn)
            except LibraryError as exc:
                errors.append({"index": index, "error": str(exc)})
        return {"imported": imported, "errors": errors}
