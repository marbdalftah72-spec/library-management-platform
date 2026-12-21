# API reference

`Library.handle(method, route, payload=None) -> (status, body)` mimics a
REST API. Bodies are JSON-able dicts. Domain errors return
`{"error": <code>, "message": ..., "details": {...}}` with status
400 (validation), 404 (not found), 409 (conflict) or 422 (domain rule).
Most payloads accept `on` (ISO date) and `actor` (audit attribution).

## Health & policy

| Route | Description |
| --- | --- |
| `GET /health` | `{status, counts}` per collection |
| `GET /summary` | Operational summary (see reporting) |
| `GET /policy` | Current circulation policy |

## Books

| Route | Description |
| --- | --- |
| `GET /books` | Search. Payload: `query`, `genre`, `author`, `language`, `format`, `tag`, `available_only`, `sort` (`title`/`author`/`year`/`year_desc`), `limit`, `offset` |
| `POST /books` | Catalogue a title: `isbn`, `title`, `author`, optional `genre`, `published_year`, `publisher`, `language`, `format`, `pages`, `tags`, `description` → 201 |
| `GET /books/{isbn}` | One title (ISBN-10 accepted, converted) |
| `PATCH /books/{isbn}` | Update any catalogue fields |
| `DELETE /books/{isbn}` | Remove (refused while copies/holds exist) |
| `GET /books/{isbn}/availability` | Copy counts by status |
| `GET /books/{isbn}/similar` | Similar titles with scores |

## Branches & copies

| Route | Description |
| --- | --- |
| `GET /branches` / `POST /branches` | List / add (`branch_id`, `name`, `city`, `capacity`) |
| `POST /copies` | Add copy (`isbn`, `branch_id`, optional `copy_id`, `condition`, `shelf`) |
| `POST /copies/{id}/transfer` | `{to_branch_id}` — refused while loaned/reserved |
| `POST /copies/{id}/status` | `{status}` for `lost`/`damaged`/`maintenance`/`available` |

## Members

| Route | Description |
| --- | --- |
| `GET /members` | List, filter by `status`/`tier` |
| `POST /members` | Register (`name`, `email`, optional `member_id`, `tier`, `home_branch_id`) → 201 |
| `GET /members/{id}` | One member |
| `GET /members/{id}/statement` | Loans, fines, reservations in one view |
| `GET /members/{id}/recommendations` | Explainable recommendations |
| `GET /members/{id}/profile` | Reading profile (genres, authors, pace) |
| `GET /members/{id}/notifications` | Inbox (`unread_only`) |
| `GET /members/{id}/loans` | Loan history (`active_only`) |
| `GET /members/{id}/fines` | Balance + fine list |
| `POST /members/{id}/suspend` / `reactivate` / `renew` / `tier` | Lifecycle actions |
| `POST /members/{id}/pay` | `{amount}` allocated oldest-first → receipt |

## Circulation

| Route | Description |
| --- | --- |
| `POST /loans` | Checkout: `{member_id, copy_id}` or `{member_id, isbn, branch_id?}` → 201 |
| `GET /loans/overdue` | Overdue report with projected fines |
| `POST /loans/{id}/return` | Returns `{loan, fine}` |
| `POST /loans/{id}/renew` | Extend due date (policy-checked) |
| `POST /loans/{id}/lost` | Close as lost, assess replacement fee |
| `POST /returns` | Return by `{copy_id}` |

## Reservations & fines

| Route | Description |
| --- | --- |
| `POST /reservations` | `{member_id, isbn}` → reservation + queue `position` |
| `POST /reservations/{id}/cancel` | Cancel; promotes next in queue |
| `POST /fines/{id}/pay` / `POST /fines/{id}/waive` | Settle or waive one fine |

## Reports, analytics, audit, maintenance

| Route | Description |
| --- | --- |
| `GET /reports/top-books` / `top-members` / `genres` / `branches` / `inventory` | Operational reports |
| `GET /analytics/demand` | Queue pressure per title, buy-more flags |
| `GET /audit` | Events filtered by `kind`/`subject`/`actor`, plus summary |
| `POST /maintenance/expire-holds` | Expire ready holds past pickup window |
| `POST /maintenance/expire-memberships` | Mark lapsed memberships expired |
| `POST /maintenance/reminders` | Send due-soon + overdue notifications |

## Example

```python
from library_platform import Library

library = Library.open("library.json")
status, loan = library.handle("POST", "/loans",
                              {"member_id": "MBR-000001", "isbn": "9780000000019"})
assert status == 201
status, body = library.handle("POST", f"/loans/{loan['loan_id']}/return", {})
```
