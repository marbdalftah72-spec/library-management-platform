# Data model

All records are dataclasses in `models.py`, serialised to one JSON document
by `repository.py` (`schema_version: 1`, policy, ID counters, collections).

## Records

| Record | Key | Fields |
| --- | --- | --- |
| `Book` | `isbn` (canonical ISBN-13) | title, author, genre, published_year, publisher, language, format, pages, tags, description |
| `Copy` | `copy_id` (`CPY-…`) | isbn, branch_id, status, condition, shelf, acquired_on |
| `Branch` | `branch_id` | name, city, capacity |
| `Member` | `member_id` (`MBR-…`) | name, email (unique), tier, status, joined_on, expires_on, home_branch_id |
| `Loan` | `loan_id` (`LON-…`) | copy_id, isbn, member_id, checked_out_on, due_on, returned_on, renewals, status |
| `Reservation` | `reservation_id` (`RSV-…`) | isbn, member_id, placed_on, status, ready_on, expires_on, copy_id |
| `Fine` | `fine_id` (`FNE-…`) | member_id, loan_id, amount, reason, assessed_on, status, paid_on |
| `Notification` | `notification_id` (`NTF-…`) | member_id, kind, message, created_on, read |
| `AuditEvent` | `event_id` (`EVT-…`) | kind, actor, subject, occurred_on, detail |

Dates are ISO `YYYY-MM-DD` strings in storage, `datetime.date` in logic.

## Status lifecycles

**Copy:** `available → loaned → available` (normal loan);
`available → reserved → loaned` (hold pickup);
`reserved → available/reserved` (cancel/expiry promotes the queue);
manual: `available ⇄ maintenance`, `→ damaged`, `→ lost`.
`loaned`/`reserved` can only be set by circulation/reservations.

**Member:** `active ⇄ suspended`; `active → expired` (sweep past
`expires_on`); `expired → active` via renewal. Only `active`, unexpired
members may borrow or reserve.

**Loan:** `active → returned` or `active → lost`. Overdue is derived
(`active` and `due_on < today`), never stored, so it can never go stale.

**Reservation:** `waiting → ready → fulfilled`; `waiting/ready →
cancelled`; `ready → expired` (pickup window missed). Queue order is
`(placed_on, reservation_id)` — strict FIFO.

**Fine:** `unpaid → paid` or `unpaid → waived`. Partial payment reduces
`amount` in place; the audit trail preserves the full history.

## Invariants

- One canonical key per title: ISBN-10 input converts to ISBN-13.
- Member emails are unique (case-insensitive).
- A copy has at most one active loan and at most one ready hold.
- A member has at most one active reservation per title, and cannot
  reserve a title they currently have on loan.
- ID counters persist with the data, so IDs are never reused after reload.
