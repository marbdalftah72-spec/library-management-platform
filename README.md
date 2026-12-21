# Library Management Platform

Author: Ammar — AI Engineer

A runnable library system in pure Python (standard library only —
no dependencies to install). It covers lending-library workflows:
cataloguing, branches and physical copies, membership tiers, circulation
(checkout / return / renewal / lost items), fair FIFO reservations, fines,
member notifications, reporting, reading analytics with explainable
recommendations, an audit trail, CSV/JSON import-export, and atomic JSON
persistence.

Three ways to drive it, all sharing one service layer:

1. **Python API** — `from library_platform import Library`
2. **API-like dispatcher** — `library.handle("POST", "/loans", {...})`
   returns `(status, dict)`, ready to sit behind an HTTP framework
3. **CLI** — `python -m library_platform --db library.json demo`

## Quick start

```bash
cd project62-library-management-platform
export PYTHONPATH=src

# Seed a demo library (3 branches, 12 classic titles, 4 members, live loans)
python3 -m library_platform --db library.json demo

python3 -m library_platform --db library.json search austen
python3 -m library_platform --db library.json report summary
python3 -m library_platform --db library.json report overdue
python3 -m library_platform --db library.json recommend MBR-000001
python3 -m library_platform --db library.json statement MBR-000002
```

Every command prints JSON. Mutating commands persist the database
atomically (temp file + rename); read-only commands never write.

### A full lending flow from the CLI

```bash
python3 -m library_platform --db library.json add-branch west "West Branch" --capacity 800
python3 -m library_platform --db library.json register "Eve Example" eve@example.org
python3 -m library_platform --db library.json checkout MBR-000005 --isbn 9780000000019
python3 -m library_platform --db library.json reserve  MBR-000002 9780000000019
python3 -m library_platform --db library.json return   --loan LON-000004
python3 -m library_platform --db library.json balance  MBR-000005
python3 -m library_platform --db library.json pay      MBR-000005 2.50
python3 -m library_platform --db library.json api GET /summary '{}'
python3 -m library_platform --db library.json maintenance reminders
```

### Embedding in Python

```python
from library_platform import Library, seed_demo

library = Library.open("library.json")   # or Library() for in-memory
seed_demo(library)

status, body = library.handle("GET", "/books", {"query": "austen"})
status, loan = library.handle("POST", "/loans",
                              {"member_id": "MBR-000001", "isbn": "9780000000057"})
print(library.reporting.summary())
print(library.analytics.recommend("MBR-000001"))
library.save("library.json")
```

See [examples/demo.py](examples/demo.py) for a scripted tour.

## Subsystems

| Module | Responsibility |
| --- | --- |
| `catalog` | Bibliographic records, ISBN-10/13 validation + conversion, tokenised search with filters/sort/pagination, availability |
| `inventory` | Branches, physical copies, transfers, condition/status control |
| `members` | Registration, tiers (standard/premium/staff/child), suspend/reactivate, renewal, expiry sweeps |
| `circulation` | Checkout, return, renewal, lost items, overdue/due-soon, reminders — all policy rules enforced in one place |
| `reservations` | FIFO hold queues, immediate ready-holds, promotion on return/cancel/expiry, pickup windows |
| `fines` | Assessment, oldest-first payment allocation (partial payments supported), waivers, balances, borrowing blocks |
| `notifications` | Member inbox with rendered templates (due soon, overdue, hold ready, fines, welcome) |
| `reporting` | Summary, overdue, top books/members, genre/branch/inventory reports, member statements |
| `analytics` | Reading profiles, explainable recommendations, similar titles, demand forecast (buy-more signals) |
| `audit` | Append-only event trail with filtered queries |
| `import_export` | Row-tolerant CSV/JSON import, CSV/JSON export |
| `repository` | Single owner of all collections, ID sequences, atomic JSON persistence |
| `policies` | One tunable `Policy` object: loan days, limits, fine rates, grace, caps, hold windows |
| `validation` | Shared input validation (ISBN checksums, email, dates, choices, tags) |
| `api` | `Library` facade + REST-like `handle(method, route, payload)` dispatcher |
| `cli` | argparse CLI with JSON output |
| `seed` | Deterministic demo dataset |

## Rules worth knowing

- ISBN-10 input is converted to canonical ISBN-13; checksums are verified.
- Loan period and loan limit depend on membership tier (premium 28 days /
  12 loans, staff 60 / 25, child 14 / 3, standard 14 / 5 by default).
- Overdue fines: 2 grace days, then 0.50/day, capped at 25.00. Unpaid
  balances at or over 10.00 block further borrowing.
- Renewals (max 2) are refused while another member waits in the queue.
- A returned copy is immediately held for the head of the reservation
  queue, who gets a 3-day pickup window and a notification.
- Every mutation writes an audit event; every date-sensitive operation
  accepts an explicit `on=` date, which keeps tests deterministic.

All numbers above come from `Policy` and can be changed in one place —
see [docs/policies.md](docs/policies.md).

## Tests

```bash
PYTHONPATH=src:. python3 -m unittest discover -s tests -t .
```

105 tests cover validation, catalog search, inventory, membership,
circulation rules, reservation queues, fine allocation, reporting,
analytics, the API dispatcher, persistence round-trips, CSV/JSON
interchange, the CLI, and the demo seed.

## Documentation

- [docs/architecture.md](docs/architecture.md) — layers and data flow
- [docs/api.md](docs/api.md) — every dispatcher route
- [docs/cli.md](docs/cli.md) — every CLI command
- [docs/data-model.md](docs/data-model.md) — records and status lifecycles
- [docs/policies.md](docs/policies.md) — circulation policy reference
- [docs/development.md](docs/development.md) — extending the platform

## Requirements

Python 3.10+. No third-party packages.

## License

MIT — see [LICENSE](LICENSE).

---

## 🖼️ Project Snapshot

![Library Management Platform cover](https://capsule-render.vercel.app/api?type=waving&color=0:0f2027,50:203a43,100:2c5364&height=160&section=header&text=Library%20Management&fontSize=38&fontColor=ffffff&animation=fadeIn)

![Library Management Platform repository card](https://github-readme-stats.vercel.app/api/pin/?username=marbdalftah72-spec&repo=library-management-platform&theme=tokyonight&hide_border=true)

[🌐 Portfolio](https://marbdalftah72-spec.github.io/portfolio/) · [💼 LinkedIn](https://www.linkedin.com/in/ammar-abdelfttah-4279b0325/) · [🐙 GitHub Profile](https://github.com/marbdalftah72-spec)
