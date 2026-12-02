# SDK Parity — TypeScript ↔ Python

`sesamehr` (Python) is a clone of [`@sesamehr/sdk`](https://github.com/SesameHR/sdk-javascript)
(TypeScript, source of truth): same modules, methods, endpoints, defaults, request bodies, BI
queries, and retry/error/header behavior, differing only in the language idioms listed below.

Reference: TS `0.8.0-beta.10` ↔ Python `0.8.0b10` (2026-12-02). The same version number on both
sides means the same SDK; Python uses PyPI's pre-release spelling (`0.8.0b10` = `0.8.0-beta.10`).

## How parity is enforced

Parity is no longer a manual audit: CI checks it on every PR and every week.

| Check | What fails it | Where |
| --- | --- | --- |
| Contract cases | Either SDK sending a different request (method, URL, query, headers, body) or returning a different result for the same call | `contract/cases/**`, runners `tests/test_contract.py` and `contract/js/run.mjs` |
| Surface check | A TS method without a Python twin, a Python method without a TS twin, or a TS method without a contract case | `contract/surface/check.py` |
| Generated code | `src/sesamehr/private/**` differing from what the generator produces for the pinned TS package | `scripts/gen_private/generate.mjs --check` |
| Weekly run | Any of the above against the latest `@sesamehr/sdk@beta`, so a TS change fails even if Python doesn't change | `.github/workflows/contract-weekly.yml` |
| Types | mypy errors in the package (it ships `py.typed`) | `typecheck` job |

State at the reference: 2,634 TS methods, all present in Python, all with at least one case;
4,117 cases, all passing on both SDKs except the known TS bugs below.

The Private API (40 bounded contexts, 2,405 methods) is generated from the published TS package
by `scripts/gen_private` (99.2% mechanically, 19 methods hand-written in
`scripts/gen_private/overrides/`; see `scripts/gen_private/REPORT.md`). Core and public modules
are hand-ported.

## Intentional language idioms (not divergences)

1. **Naming**: methods, accessors, arguments and model fields are `snake_case`. `workStats` → `work_stats`, `firstName` → `first_name`, `getHRHome` → `get_hr_home`, `n8nWebhook` → `n8n_webhook`.
2. **`as()` → `as_()`** (`as` is a reserved word). Same semantics: memoized per actor, bounded at 256.
3. **Synchronous**: no `async`/`await`. Calls block.
4. **`timeout` in seconds** (TS uses milliseconds). Default 30.
5. **Keyword arguments instead of options objects**: fields of TS `*Params` interfaces become keyword arguments; TS index signatures and free-form `QueryParams` become a `params: dict` merged verbatim. Path parameters stay positional, and date-range `from`/`to` are positional (`from` is a reserved word).
6. **Absent vs null**: TS drops `undefined` keys and keeps `null`. Private API methods default optional arguments to `UNSET` (omitted) and send an explicit `None` as JSON `null`; hand-written modules treat `None` as "not given", like the TS `?? default` they mirror.
7. **pydantic models instead of interfaces**: responses are permissive models (every field optional, unknown fields kept in `model_extra`), so validation never rejects data the TS `as T` cast would accept. Binary responses are `bytes` (TS `ArrayBuffer`).
8. **Lazy Private API**: `sdk.core`, `sdk.schedule`, … are imported on first access, so `import sesamehr` does not load 280 modules.
9. **OAuth helpers omitted**: `configFromCredentials`, `SesameSDK.fromCredentials`, `SesameCredentials`. Authenticate with a private token, `login()` or `auto_login()`. (`contract/exclusions.json`)

## Known TS bugs (Python is right; the case encodes the correct behavior)

Listed in `contract/known-divergences/`: the TS run reports them as expected failures and fails
when one starts passing, so the entry gets removed.

| Case | TS behavior | Status |
| --- | --- | --- |
| `core.bi.v2-envelope-unwrapped`, `checks.history.v2_envelope`, `reports.query.v2Envelope` | BI queries send `X-Bi-Version: 2` but return the `{data, meta}` envelope instead of the rows | Fixed in [SesameHR/sdk-javascript#15](https://github.com/SesameHR/sdk-javascript/pull/15), pending merge into `beta` |
| `documents.downloadUrl.missingUrl` | Throws a plain `Error` instead of a `SesameError` | Open |

Other TS issues found during the port, mirrored in Python because they are not wrong requests:

- `recruitmentContext.config.uploadCareerPortalImage(companyId, formData)` sends a `FormData` through the JSON helper, so the body arrives as `{}`; only the params-object form works.
- `contracts.statusSummary` ignores `limit`/`offset`, and `contracts.byType` ignores `offset`; Python only accepts the parameters TS uses.
- The dev-environment login says "expected sq1..sq13" but accepts any `sq<digits>`.
- `appendFieldErrors` documents that a plain array leaves the 422 message untouched, but appends its entries; Python follows the code.
- `workStats.workedHours`, `departments.list`, `checks.types` and `documents.directories` return 403 against the live API; both SDKs send the same request.

## Python fixes made during the port

- `validate_subdomain` accepted a trailing newline (`"back-eu1\n"`); it now validates the whole string, like TS.
- Check timestamps: TS replaces only the first space with `T`; the June audit said "all spaces", which was wrong. Python now matches TS.
- Annotations such as `list[Foo]` inside classes that define a `list` method resolved to the method, breaking users' type checking; they are now `builtins.list[...]`.
- Minimum `httpx` is 0.28: 0.27 does not percent-encode `}` in paths, and one backend route literally ends in `}`.

## History

- 2026-06-14: manual audit, TS `0.5.0` ↔ Python `0.1.0` (15 modules, 67 tests, smoke test 34/35).
- 2026-12-02: BI v2 in Python `0.1.1`; full port to TS `0.8.0-beta.10` as Python `0.8.0b10`, with the contract CI above replacing the manual audit.
