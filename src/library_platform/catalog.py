"""Catalog subsystem: bibliographic records and discovery search."""
from __future__ import annotations

import re

from .errors import ConflictError, NotFoundError, ValidationError
from .models import BOOK_FORMATS, Book
from .validation import (
    normalize_isbn,
    optional_text,
    require_text,
    validate_choice,
    validate_tags,
    validate_year,
)


class CatalogService:
    def __init__(self, repo, audit=None):
        self.repo = repo
        self.audit = audit

    def add_book(self, isbn, title, author, *, genre="general", published_year=2000,
                 publisher="", language="en", format="paperback", pages=0,
                 tags=None, description="", actor="system", on=None):
        isbn = normalize_isbn(isbn)
        if self.repo.get("books", isbn) is not None:
            raise ConflictError(f"book already catalogued: {isbn}")
        if isinstance(pages, bool) or not isinstance(pages, int) or pages < 0:
            raise ValidationError("pages must be a non-negative integer")
        book = Book(
            isbn=isbn,
            title=require_text(title, "title"),
            author=require_text(author, "author"),
            genre=require_text(genre, "genre", max_length=80).lower(),
            published_year=validate_year(published_year),
            publisher=optional_text(publisher, "publisher"),
            language=require_text(language, "language", max_length=20).lower(),
            format=validate_choice(format, "format", BOOK_FORMATS),
            pages=pages,
            tags=validate_tags(tags),
            description=optional_text(description, "description"),
        )
        self.repo.put("books", book)
        if self.audit:
            self.audit.record("book_added", isbn, actor=actor, detail=book.title, on=on)
        return book

    def get_book(self, isbn):
        isbn = normalize_isbn(isbn)
        book = self.repo.get("books", isbn)
        if book is None:
            raise NotFoundError(f"book not found: {isbn}")
        return book

    def update_book(self, isbn, *, actor="system", on=None, **fields):
        book = self.get_book(isbn)
        allowed = {"title", "author", "genre", "published_year", "publisher",
                   "language", "format", "pages", "tags", "description"}
        unknown = set(fields) - allowed
        if unknown:
            raise ValidationError(f"unknown book fields: {sorted(unknown)}")
        for key, value in fields.items():
            if key in ("title", "author"):
                value = require_text(value, key)
            elif key == "genre":
                value = require_text(value, key, max_length=80).lower()
            elif key == "published_year":
                value = validate_year(value)
            elif key == "format":
                value = validate_choice(value, key, BOOK_FORMATS)
            elif key == "tags":
                value = validate_tags(value)
            elif key == "pages":
                if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                    raise ValidationError("pages must be a non-negative integer")
            else:
                value = optional_text(value, key)
            setattr(book, key, value)
        if self.audit:
            self.audit.record("book_updated", book.isbn, actor=actor,
                              detail=", ".join(sorted(fields)), on=on)
        return book

    def remove_book(self, isbn, *, actor="system", on=None):
        book = self.get_book(isbn)
        copies = [c for c in self.repo.all("copies") if c.isbn == book.isbn]
        if copies:
            raise ConflictError(
                f"cannot remove {book.isbn}: {len(copies)} copies still exist; "
                "retire copies first")
        active = [r for r in self.repo.all("reservations")
                  if r.isbn == book.isbn and r.status in ("waiting", "ready")]
        if active:
            raise ConflictError(f"cannot remove {book.isbn}: active reservations exist")
        self.repo.remove("books", book.isbn)
        if self.audit:
            self.audit.record("book_removed", book.isbn, actor=actor, detail=book.title, on=on)
        return book

    # -- discovery ----------------------------------------------------------
    def search(self, query="", *, genre=None, author=None, language=None,
               format=None, tag=None, year_from=None, year_to=None,
               available_only=False, sort="title", limit=None, offset=0):
        """Tokenised AND search over title/author/genre/tags/description."""
        if sort not in ("title", "author", "year", "year_desc"):
            raise ValidationError(f"unknown sort: {sort}")
        if limit is not None and (not isinstance(limit, int) or limit <= 0):
            raise ValidationError("limit must be a positive integer")
        if not isinstance(offset, int) or offset < 0:
            raise ValidationError("offset must be a non-negative integer")
        tokens = [t for t in re.split(r"\W+", (query or "").lower()) if t]
        results = []
        for book in self.repo.all("books"):
            haystack = " ".join([book.title, book.author, book.genre,
                                 " ".join(book.tags), book.description, book.isbn]).lower()
            if tokens and not all(t in haystack for t in tokens):
                continue
            if genre and book.genre != genre.lower():
                continue
            if author and author.lower() not in book.author.lower():
                continue
            if language and book.language != language.lower():
                continue
            if format and book.format != format:
                continue
            if tag and tag.lower() not in book.tags:
                continue
            if year_from is not None and book.published_year < year_from:
                continue
            if year_to is not None and book.published_year > year_to:
                continue
            if available_only and self.availability(book.isbn)["available"] == 0:
                continue
            results.append(book)
        key_funcs = {
            "title": lambda b: b.title.lower(),
            "author": lambda b: (b.author.lower(), b.title.lower()),
            "year": lambda b: (b.published_year, b.title.lower()),
            "year_desc": lambda b: (-b.published_year, b.title.lower()),
        }
        results.sort(key=key_funcs[sort])
        if offset:
            results = results[offset:]
        if limit is not None:
            results = results[:limit]
        return results

    def availability(self, isbn):
        book = self.get_book(isbn)
        counts = {}
        for copy in self.repo.all("copies"):
            if copy.isbn == book.isbn:
                counts[copy.status] = counts.get(copy.status, 0) + 1
        return {
            "isbn": book.isbn,
            "total": sum(counts.values()),
            "available": counts.get("available", 0),
            "by_status": counts,
        }

    def genres(self):
        counts = {}
        for book in self.repo.all("books"):
            counts[book.genre] = counts.get(book.genre, 0) + 1
        return dict(sorted(counts.items()))

    def authors(self):
        counts = {}
        for book in self.repo.all("books"):
            counts[book.author] = counts.get(book.author, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))

    def list_books(self):
        return sorted(self.repo.all("books"), key=lambda b: b.title.lower())
