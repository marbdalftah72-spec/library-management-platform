# CLI reference

```
python3 -m library_platform [--db PATH] <command> [options]
```

`--db` defaults to `library.json` in the working directory. All output is
JSON (except `export-books`, which prints CSV). Errors print a structured
JSON body to stderr and exit with code 2. Commands marked *(read-only)*
never write the database.

| Command | Description |
| --- | --- |
| `init` | Create/open the database and show collection counts |
| `demo [--on DATE]` | Seed demo data (empty catalog required) |
| `add-branch ID NAME [--city C] [--capacity N]` | Add a branch |
| `add-book ISBN TITLE AUTHOR [--genre G] [--year Y] [--publisher P] [--pages N] [--tags a,b]` | Catalogue a title |
| `add-copy ISBN BRANCH [--shelf S] [--condition C]` | Add a physical copy |
| `register NAME EMAIL [--tier T] [--branch B] [--on DATE]` | Register a member |
| `search [QUERY] [--genre G] [--author A] [--available] [--limit N]` *(read-only)* | Tokenised catalog search |
| `books` / `members` / `health` *(read-only)* | Listings and counts |
| `checkout MEMBER (--copy ID \| --isbn ISBN) [--branch B] [--on DATE]` | Loan a copy |
| `return [COPY] [--loan ID] [--on DATE]` | Return a copy or loan |
| `renew LOAN [--on DATE]` | Renew a loan |
| `reserve MEMBER ISBN [--on DATE]` | Place a reservation (shows queue position) |
| `cancel-reservation ID [--on DATE]` | Cancel a reservation |
| `pay MEMBER AMOUNT [--on DATE]` | Pay towards fines (oldest first) |
| `balance MEMBER` *(read-only)* | Outstanding fine balance |
| `statement MEMBER [--on DATE]` *(read-only)* | Full member statement |
| `recommend MEMBER [--limit N]` *(read-only)* | Recommendations with reasons |
| `notifications MEMBER [--unread]` *(read-only)* | Member inbox |
| `report KIND [--on DATE]` *(read-only)* | `summary`, `overdue`, `top-books`, `top-members`, `genres`, `branches`, `inventory`, `demand` |
| `audit [--kind K] [--subject S]` *(read-only)* | Audit trail |
| `export-books` *(read-only)* | Catalog as CSV on stdout |
| `import-books PATH` | Import books CSV (row-tolerant, reports bad lines) |
| `api METHOD ROUTE [JSON]` | Call the API dispatcher directly |
| `maintenance KIND [--on DATE]` | `expire-holds`, `expire-memberships`, `reminders` |

## Worked example

```bash
export PYTHONPATH=src
python3 -m library_platform --db library.json demo --on 2026-12-20
python3 -m library_platform --db library.json search "le guin" --available
python3 -m library_platform --db library.json checkout MBR-000003 --isbn 9780000000057 --on 2026-12-20
python3 -m library_platform --db library.json report overdue --on 2026-12-20
python3 -m library_platform --db library.json api GET /members/MBR-000001/statement '{"on":"2026-12-20"}'
```

Install the package (`pip install .`) to get the `library-platform`
console script with the same interface.
