"""Analytics subsystem: reading patterns and title recommendations.

Recommendations are transparent and explainable: score = genre affinity +
author affinity + tag overlap + popularity, with a human-readable reason
per suggestion. No black box, no external data.
"""
from __future__ import annotations

from collections import Counter
from datetime import date

from .errors import NotFoundError
from .validation import parse_date


class AnalyticsService:
    def __init__(self, repo):
        self.repo = repo

    def _member_loans(self, member_id):
        if self.repo.get("members", member_id) is None:
            raise NotFoundError(f"member not found: {member_id}")
        return [l for l in self.repo.all("loans") if l.member_id == member_id]

    def member_profile(self, member_id, *, on=None):
        on = parse_date(on) if on is not None else date.today()
        loans = self._member_loans(member_id)
        genres, authors, tags = Counter(), Counter(), Counter()
        durations = []
        for loan in loans:
            book = self.repo.get("books", loan.isbn)
            if book:
                genres[book.genre] += 1
                authors[book.author] += 1
                tags.update(book.tags)
            if loan.returned_on:
                durations.append(
                    (parse_date(loan.returned_on) - parse_date(loan.checked_out_on)).days)
        return {
            "member_id": member_id,
            "total_loans": len(loans),
            "distinct_titles": len({l.isbn for l in loans}),
            "favourite_genres": genres.most_common(5),
            "favourite_authors": authors.most_common(5),
            "favourite_tags": tags.most_common(8),
            "average_loan_days": round(sum(durations) / len(durations), 1) if durations else None,
            "return_rate": round(
                sum(1 for l in loans if l.status == "returned") / len(loans), 3) if loans else None,
        }

    def recommend(self, member_id, *, limit=5, available_only=True):
        loans = self._member_loans(member_id)
        read_isbns = {l.isbn for l in loans}
        genres, authors, tags = Counter(), Counter(), Counter()
        for loan in loans:
            book = self.repo.get("books", loan.isbn)
            if book:
                genres[book.genre] += 1
                authors[book.author] += 1
                tags.update(book.tags)
        popularity = Counter(l.isbn for l in self.repo.all("loans"))
        scored = []
        for book in self.repo.all("books"):
            if book.isbn in read_isbns:
                continue
            if available_only and not any(
                    c.isbn == book.isbn and c.status == "available"
                    for c in self.repo.all("copies")):
                continue
            score, reasons = 0.0, []
            if genres.get(book.genre):
                score += 3.0 * genres[book.genre]
                reasons.append(f"you read {book.genre}")
            if authors.get(book.author):
                score += 5.0 * authors[book.author]
                reasons.append(f"more by {book.author}")
            overlap = [t for t in book.tags if tags.get(t)]
            if overlap:
                score += 1.5 * sum(tags[t] for t in overlap)
                reasons.append("tags: " + ", ".join(sorted(overlap)))
            if popularity.get(book.isbn):
                score += min(popularity[book.isbn], 10) * 0.2
                reasons.append("popular with members")
            if not loans:
                score += min(popularity.get(book.isbn, 0), 10) * 0.2 + 1.0
                reasons.append("popular starting point")
            if score > 0:
                scored.append({"isbn": book.isbn, "title": book.title,
                               "author": book.author, "genre": book.genre,
                               "score": round(score, 2), "reasons": reasons})
        scored.sort(key=lambda r: (-r["score"], r["title"].lower()))
        return scored[:limit]

    def similar_titles(self, isbn, *, limit=5):
        from .validation import normalize_isbn
        isbn = normalize_isbn(isbn)
        source = self.repo.get("books", isbn)
        if source is None:
            raise NotFoundError(f"book not found: {isbn}")
        scored = []
        for book in self.repo.all("books"):
            if book.isbn == isbn:
                continue
            score = 0
            if book.genre == source.genre:
                score += 3
            if book.author == source.author:
                score += 5
            score += 2 * len(set(book.tags) & set(source.tags))
            if score:
                scored.append({"isbn": book.isbn, "title": book.title,
                               "author": book.author, "score": score})
        scored.sort(key=lambda r: (-r["score"], r["title"].lower()))
        return scored[:limit]

    def demand_forecast(self):
        """Titles with waiting queues vs available copies: buy-more signals."""
        rows = []
        for book in self.repo.all("books"):
            waiting = sum(1 for r in self.repo.all("reservations")
                          if r.isbn == book.isbn and r.status in ("waiting", "ready"))
            copies = [c for c in self.repo.all("copies") if c.isbn == book.isbn]
            available = sum(1 for c in copies if c.status == "available")
            loans = sum(1 for l in self.repo.all("loans") if l.isbn == book.isbn)
            pressure = waiting + max(0, loans - len(copies))
            if waiting or loans:
                rows.append({"isbn": book.isbn, "title": book.title,
                             "waiting": waiting, "copies": len(copies),
                             "available": available, "loans": loans,
                             "pressure": pressure,
                             "suggest_more_copies": waiting > available and waiting > 0})
        rows.sort(key=lambda r: (-r["pressure"], r["title"].lower()))
        return rows
