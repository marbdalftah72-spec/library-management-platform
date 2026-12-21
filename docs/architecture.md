# Architecture

## Layers

```
CLI (cli.py) ──────────────┐
API dispatcher (api.py) ───┤
Embedded code ─────────────┘
                           ▼
        Services (catalog, inventory, members, circulation,
        reservations, fines, notifications, reporting,
        analytics, import_export, audit)
                           ▼
        Repository (collections, ID sequences, JSON persistence)
                           ▼
        Models + Policy + Validation + Errors
```

- **Models** (`models.py`) are plain dataclasses with `to_dict`/`from_dict`.
  They hold data only; no business rules.
- **Services** own the rules. Each service receives the shared `Repository`
  plus the collaborators it needs (e.g. circulation receives members, fines
  and reservations). Services never keep private copies of records, so
  reports and analytics always see the same state circulation mutates.
- **Repository** is the single owner of every collection and of the ID
  counters (`MBR-000001`, `LON-000001`, …). Persistence is one JSON document
  written atomically (temp file in the same directory, then `os.replace`),
  so a crash mid-save cannot corrupt the database.
- **API dispatcher** (`Library.handle`) maps `(method, route, payload)` to
  service calls and translates domain errors into HTTP-style status codes
  with structured error bodies. It is transport-agnostic: put it behind
  `http.server`, a framework, or call it directly.
- **CLI** is a thin argparse shell over the same services. It loads the
  database, runs one command, prints JSON, and saves only if the command
  mutates state.

## Cross-subsystem flows

**Checkout** (`circulation.checkout`) checks, in order: member exists →
membership borrowable (active, unexpired) → fine block → copy exists →
copy available or reserved *for this member* → tier loan limit. It then
creates the loan, flips the copy to `loaned`, fulfils any ready hold,
audits, and notifies.

**Return** closes the loan, assesses an overdue fine if past the grace
period, then offers the copy to the head of the reservation queue
(`reservations.promote_next`): the copy becomes `reserved` with a pickup
deadline and the waiting member is notified; otherwise it becomes
`available`.

**Reservation placement** validates membership, duplicate holds, the
reservation limit, and "not already on loan to you". If a copy is sitting
available and the placer heads the queue, the hold becomes `ready`
immediately.

**Maintenance sweeps** (expire holds, expire memberships, send reminders)
are explicit operations — via API routes or `maintenance` CLI commands —
rather than background threads, which keeps behaviour deterministic and
easy to schedule from cron.

## Determinism

Every date-sensitive operation accepts `on=` (a `date` or ISO string).
Production callers omit it (today is used); tests pin it, so the whole
suite is reproducible on any day.

## Errors

All domain failures raise subclasses of `LibraryError` with a stable
`code`: `validation_error`, `not_found`, `conflict`, `circulation_error`,
`reservation_error`, `fine_error`, `persistence_error`. The dispatcher maps
them to 400/404/409/422; the CLI prints the same structure to stderr and
exits with code 2.
