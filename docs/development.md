# Development

## Layout

```
src/library_platform/   package (21 modules, stdlib only)
tests/                  unittest suite (105 tests) + shared fixtures
docs/                   this documentation
examples/demo.py        scripted tour
```

## Running tests

```bash
PYTHONPATH=src:. python3 -m unittest discover -s tests -t .
PYTHONPATH=src:. python3 -m unittest tests.test_circulation -v   # one file
```

Tests pin dates through the `on=` parameter and build fixtures via
`tests/helpers.make_library()`, so they pass on any day, in any timezone.

## Adding a subsystem

1. Add records to `models.py` (dataclass + `to_dict`/`from_dict`) and
   register the collection in `repository.COLLECTIONS` / `_KEY_FIELDS`.
2. Write a service class taking `(repo, audit=None, notifications=None)`
   plus any collaborators. Validate inputs with `validation.py`, raise
   typed errors from `errors.py`, audit every mutation.
3. Wire it in `api.Library.__init__`, add dispatcher routes, and add CLI
   commands if it should be operator-facing.
4. Add tests next to the existing files, reusing `make_library()`.

## Design conventions

- **No private state in services.** Everything lives in the repository;
  services are stateless rule engines over shared data.
- **Derived, not stored.** Overdue, availability, balances and queue
  positions are computed from base records, so they cannot drift.
- **Explicit time.** No hidden `today()` in business logic paths that
  tests need to control — `on=` threads through every operation.
- **Errors are data.** `LibraryError.to_dict()` is the one error shape for
  API and CLI alike.
- **Stdlib only.** If a feature seems to need a dependency, it is out of
  scope for the core; build it as an outer layer over `Library.handle`.

## Persistence format

One JSON file: `schema_version`, `policy`, `counters`, `collections`.
Saves are atomic (temp file + rename). Loading a file with a different
schema version raises `PersistenceError` instead of guessing.
