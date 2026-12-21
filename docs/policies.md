# Circulation policy

Every tunable rule lives in one `Policy` object (`policies.py`), stored in
the database file so a library's rules travel with its data.

| Setting | Default | Meaning |
| --- | --- | --- |
| `loan_days` | 14 | Standard-tier loan period |
| `max_loans` | 5 | Standard-tier simultaneous loans |
| `max_renewals` | 2 | Renewals per loan |
| `renewal_days` | 14 | Days added per renewal (from max(today, due date)) |
| `fine_per_day` | 0.50 | Overdue charge per billable day |
| `grace_days` | 2 | Overdue days forgiven before fines start |
| `max_fine` | 25.00 | Cap on a single overdue fine |
| `lost_item_fee` | 40.00 | Replacement charge for a lost item |
| `hold_days` | 3 | Pickup window for a ready reservation |
| `max_reservations` | 5 | Active reservations per member |
| `fine_block_threshold` | 10.00 | Unpaid balance at/above which borrowing blocks |
| `membership_days` | 365 | Membership length on registration/renewal |

## Tiers

| Tier | Max loans | Loan days |
| --- | --- | --- |
| standard | policy `max_loans` (5) | policy `loan_days` (14) |
| premium | 12 | 28 |
| staff | 25 | 60 |
| child | 3 | 14 |

Customising the base policy scales the standard tier; other tiers keep at
least their table values, so raising the base never demotes premium/staff.

## Customising

```python
from library_platform import Library, Policy

library = Library(policy=Policy(loan_days=21, fine_per_day=0.25, grace_days=3))
```

Or edit the `policy` object inside the JSON database file; it is validated
on load and invalid values raise `ValidationError`.

## Fine arithmetic

`fine = min(max(0, overdue_days - grace_days) * fine_per_day, max_fine)`,
rounded to cents. Example with defaults: 6 days overdue → 4 billable days
→ 2.00. The overdue report projects this amount for still-active loans so
members see exactly what returning today would cost.
