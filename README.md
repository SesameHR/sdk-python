# Sesame HR Python SDK

Official Python SDK for the [Sesame HR](https://www.sesamehr.com) API. Synchronous client built on `httpx` with `pydantic` models. Python port of [`@sesamehr/sdk`](https://github.com/SesameHR/sdk-javascript): same methods, same requests (see [PARITY.md](PARITY.md)).

## Install

```bash
pip install sesamehr
```

Requires Python 3.10+.

## Quickstart

Authenticate with a private token — no OAuth required:

```python
from sesamehr import SesameSDK

sdk = SesameSDK(
    token="your-private-token",
    region="EU1",
    company_id="your-company-id",
    employee_id="your-employee-id",
)

for employee in sdk.employees.working():
    print(employee.name, employee.work_status)
```

Or login with email + password (same flow the SSO uses internally — no OAuth, no redirects):

```python
sdk = SesameSDK.login("user@company.com", "****")
sdk.checks.clock_in()
```

The client holds an HTTP connection pool; use it as a context manager (or call `sdk.close()`) in long-running apps:

```python
with SesameSDK.login("user@company.com", "****") as sdk:
    stats = sdk.work_stats.summary("2026-06-01", "2026-06-30")
    print(stats.seconds_worked, stats.balance)
```

## Modules

| Module | Description |
| --- | --- |
| `sdk.employees` | List/search employees, work status, counts, `me()` profile with roles & permissions |
| `sdk.checks` | Clock in/out, breaks, check history, hours aggregation, check requests |
| `sdk.vacations` | Calendars, balances, day-off history, requests |
| `sdk.work_stats` | Hours worked vs expected, balance, averages |
| `sdk.evaluations` | Performance evaluations and results |
| `sdk.documents` | Browse directories, list/upload/download documents |
| `sdk.expenses` | Personal and company expenses, categories |
| `sdk.announcements` | Company announcements |
| `sdk.job_charges` | Job positions and assigned employees |
| `sdk.recruitment` | Vacancies, totals, candidates |
| `sdk.team` | Team status, manage checks, approve/reject requests (admin) |
| `sdk.reports` | Raw BI queries against any Sesame BI table |
| `sdk.contracts` | Contracts, expirations, type/status breakdowns |
| `sdk.notifications` | Push notifications to the mobile app |
| `sdk.community` | Wall channels, posts and comments; publish posts |
| `sdk.departments` | Departments |
| `sdk.salaries` | Salary roster, history, current salary, gender pay reports |
| `sdk.schedule_templates` | Schedule templates |
| `sdk.analytics` | Ready-made BI analytics (absences, shifts, profile completeness, demographics, checks by device/office) |

### Private API

Every bounded context of the backend Private API (`/private/<context>/v<n>`) is available too, with one method per route: `sdk.core`, `sdk.schedule`, `sdk.contract_context`, `sdk.document_context`, `sdk.request`, `sdk.agenda`, `sdk.okr`, `sdk.payroll`, `sdk.ai` and the rest (40 contexts). They are imported the first time you use them.

```python
events = sdk.agenda.agenda.list(employee_id, from_="2026-06-01", to="2026-06-30")
sdk.agenda.agenda.create(title="Review", start_date="2026-06-10", end_date="2026-06-10")
```

Optional arguments you leave out are not sent; passing `None` sends JSON `null`.

All methods return pydantic models with snake_case attributes (the camelCase API fields are mapped automatically; unknown fields are kept in `model_extra`).

### Examples

```python
# Check history for a date range (positional from/to)
entries = sdk.checks.history("2026-06-01", "2026-06-12", employee="ana")

# Vacation balance for the current year
balances = sdk.vacations.balance_by_employee()

# Raw BI query
from sesamehr import BI_TABLES, BI_TEMPORAL

rows = sdk.reports.query({
    "from": BI_TABLES["checks"],
    "select": [
        {"field": "core_context_employee.name", "alias": "name"},
        {"field": "schedule_context_check.seconds_worked", "aggregate": "SUM", "alias": "total"},
    ],
    "where": [{"field": "schedule_context_check.date", "operation": BI_TEMPORAL["this_month"]}],
    "group_by": ["core_context_employee.name"],
})

# Publish a post with an image to a community channel
with open("photo.png", "rb") as f:
    sdk.community.create_post(
        channel_id="...",
        content="Hello from Python!",
        file=f,
        file_name="photo.png",
    )
```

### Acting as another employee

A multi-company or multi-employee user can act as any of their own employee records (this is not admin impersonation):

```python
acting = sdk.as_("11111111-2222-3333-4444-555555555555", company_id="...")
acting.checks.clock_in()
```

### Development environments

Regions `sq1`–`sq13` target the development backends (`environment="development"` is set for you). BI is blocked there unless you pass a `bi_base_url` such as the `gateway-sqx` gateway.

```python
sdk = SesameSDK.login("user@company.com", "****", server="sq1")
```

## Error handling

```python
from sesamehr import SesameApiError, SesameConnectionError

try:
    sdk.checks.clock_in()
except SesameApiError as e:
    # 422s carry the per-field detail: [{"field": "items.0.name", "message": "..."}]
    print(e.status, e.message, e.errors)
except SesameConnectionError as e:
    print("network problem:", e)
```

Requests are retried automatically (2 retries, 500 ms delay) on connection errors and 5xx responses; 4xx responses and timeouts are not retried.

## Differences vs the TypeScript SDK

- Synchronous API (no `await`).
- `sdk.as(...)` is `sdk.as_(...)` (`as` is a reserved word).
- TS options objects become keyword arguments: `sdk.employees.list({ limit: 5 })` → `sdk.employees.list(limit=5)`. Free-form query objects go in `params={...}`.
- Methods and fields are snake_case: `sdk.workStats.summary()` → `sdk.work_stats.summary()`, `employee.workStatus` → `employee.work_status`.
- `timeout` is in **seconds** (TS uses milliseconds). Default: 30.
- Date-range methods take `from`/`to` as positional arguments (`from` is a reserved word in Python): `sdk.checks.history("2026-06-01", "2026-06-12")`.
- OAuth helpers (`fromCredentials`) are not included — authenticate with a private token, `SesameSDK.login()`, or `SesameSDK.auto_login()`.

## Development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e . --group dev   # pip >= 25.1
pytest
mypy
```

Parity with the TS SDK (CI runs all of this, plus a weekly run against the latest TS beta):

```bash
npm ci --prefix contract/js && node contract/js/run.mjs   # contract cases against the TS SDK
python contract/surface/check.py                           # every TS method exists here and has a case
npm ci --prefix scripts/gen_private
node scripts/gen_private/generate.mjs [--sdk <version>]    # regenerate src/sesamehr/private
node scripts/gen_private/generate.mjs --check              # fail if generated code is stale
```

Versioning: the Python version is the TS version it matches, in PyPI spelling (`0.8.0b10` = TS `0.8.0-beta.10`).

## License

MIT
