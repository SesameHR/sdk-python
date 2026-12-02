# Contract cases: one spec, two SDKs

Every JSON file under `cases/` is a list of cases. Each case describes one SDK call
and the HTTP traffic it must produce. The same case runs against the TS SDK
(`@sesamehr/sdk` from npm, `js/run.mjs`) and against this package
(`tests/test_contract.py`). If both pass, both SDKs send the same requests.

## Case shape

```json
{
  "id": "agenda.agenda.update.basic",
  "config": {"companyId": "company-2"},
  "now": "2026-06-10T10:00:00Z",
  "js": {"call": "agenda.agenda.update", "args": ["evt-1", {"title": "Demo", "startDate": "2026-01-01"}]},
  "py": {"call": "agenda.agenda.update", "args": ["evt-1"], "kwargs": {"title": "Demo", "start_date": "2026-01-01"}},
  "responses": [{"status": 200, "json": {"data": {"id": "evt-1"}}}],
  "expect": {
    "requests": [{
      "method": "PUT",
      "url": "https://back-eu1.sesametime.com/private/agenda/v1/agenda-events/evt-1",
      "query": [["limit", "5"]],
      "headers": {"authorization": "Bearer test-token", "csid": "company-1"},
      "json": {"title": "Demo", "startDate": "2026-01-01"},
      "bodyContains": ["name=\"notifyEmployee\""]
    }],
    "result": {"id": "evt-1"},
    "error": {"name": "SesameApiError", "status": 422}
  }
}
```

| Field | Meaning |
| --- | --- |
| `id` | Unique across all files (both runners fail on duplicates): `<accessor path>.<method>.<variant>`. |
| `config` | Optional overrides of the default config, in TS (camelCase) keys. Default: `{"token": "test-token", "region": "EU1", "companyId": "company-1", "employeeId": "employee-1"}`. The Python runner converts every key to snake_case (`baseUrl` → `base_url`, `environment` → `environment`) and `timeout` from ms to seconds. |
| `now` | Optional frozen clock (ISO 8601) for date-dependent methods (`today`, `thisWeek`, …). Both runners always run with the local time zone set to UTC. |
| `js.call` / `py.call` | Dotted accessor path from the SDK instance. A path starting with `SesameSDK.` is a static/class method (`SesameSDK.login`). A path starting with `module.` is a package-level function (`module.directLogin` / `module.direct_login`). Python paths are snake_case. Python static and `module.` calls get `transport=` appended. |
| `js.via` / `py.via` | Optional chain applied to the SDK instance before resolving `call`: `[{"call": "as", "args": ["employee-2", {"companyId": "company-2"}]}]` (Python: `{"call": "as_", "args": ["employee-2"], "kwargs": {"company_id": "company-2"}}`). Each step's return value becomes the new root. |
| `js.args` | Positional arguments, exactly as a TS caller writes them. |
| `py.args` / `py.kwargs` | The same call in Python idiom (PARITY.md: snake_case, keyword args instead of `*Params` objects, `from`/`to` positional). |
| `responses` | Served in order, one per request; the last one repeats. Each is `{"status", "json"}` or `{"status", "body": "<raw text>"}` or `{"status", "bytes": "<base64>"}` (no body key = empty body). `{"error": "connection"}` / `{"error": "timeout"}` fail the request at the network level instead (TS: `TypeError('fetch failed')` / `DOMException` `TimeoutError`; Python: `httpx.ConnectError` / `httpx.ReadTimeout`). Default: one `200` with `{"data": []}`. |
| `expect.requests` | Every request the call makes, in order (the count must match). Each key present is checked; keys left out are not. `url` is scheme + host + path, without the query. `query` is compared as an unordered multiset of decoded `[key, value]` pairs (`[]` = no query string). `headers` checks only the names listed, case-insensitively; a `null` value means the header must be absent. `json` is the body parsed as JSON; `json: null` = no body. `bodyContains` checks raw substrings of the body bytes (multipart). |
| `expect.result` | Optional. The return value as JSON (ignored when `expect.error` is set). Python models are compared through `model_dump(mode="json", by_alias=True, exclude_unset=True)`; binary (TS `ArrayBuffer`/typed array, Python `bytes`) as `{"$bytes": "<base64>"}`; an SDK instance as the string `"$SesameSDK"`; `undefined`/`None` as `null`. |
| `expect.error` | Optional. The call must raise an SDK error (`SesameError` subclass) whose class name is `name`. Optional `status`, `message` (exact; Python `exc.message`) and `errors` (JSON deep-equal with `exc.errors`). |

JSON comparisons (`json`, `result`, `errors`) are strict deep equality, key order aside: `true` never
equals `1` (unlike Python's `==`); `1` and `1.0` are equal (JS cannot tell them apart).

Retries wait 0 ms in both runners (TS: the `setTimeout` behind `withRetry`'s 500 ms sleep;
Python: `sesamehr.retry.time.sleep`).

### Argument markers

Binary and multipart arguments can't be written as plain JSON, so these objects are replaced
(recursively, anywhere inside `args`, `kwargs` and `via` steps) before the call:

| Marker | TS runner | Python runner |
| --- | --- | --- |
| `{"$blob": "<base64>", "type": "<mime>"}` (`type` optional) | `new Blob([bytes], {type})` | — |
| `{"$formData": [["name", "Doc"], ["document", {"$blob": "aGVsbG8="}, "a.pdf"]]}` | `FormData`, `append(key, value[, filename])` per entry, in order | — |
| `{"$bytes": "<base64>"}` | `Uint8Array` | `bytes` |
| `{"$tuple": [ ... ]}` | — | `tuple(...)` (httpx file tuples: `{"$tuple": ["a.pdf", {"$bytes": "aGVsbG8="}]}`) |

Multipart requests are checked with `bodyContains` (e.g. `name="document"; filename="a.pdf"`);
leave `json` out.

## Running

```sh
# Python
.venv/bin/pytest tests/test_contract.py -k <id-prefix>

# TS, against the version pinned in js/package-lock.json
npm ci --prefix contract/js
node contract/js/run.mjs [--filter <id-prefix>]... [-v]
node contract/js/run.mjs --sdk beta              # another npm version / dist-tag (temp install)
node contract/js/run.mjs --sdk ../sdk-javascript # a local package dir (built) or JS entry file
node contract/js/run.mjs --cases some/file.json  # cases from another file or directory
```

The TS runner prints one line per failing case with every mismatch and the requests actually
sent (`-v` also lists passing cases) and exits non-zero on any failure, any unexpectedly passing
known divergence, a duplicate id, or a `--filter` that matches nothing.

## Surface check

```sh
.venv/bin/python contract/surface/check.py [--report-only] [--prefix <ts path>] [--list] [--sdk <spec>]
```

Walks a TS `SesameSDK` instance (module properties recursively, prototype methods minus the
`private`/`protected` members declared in the shipped `.d.ts`, `SesameSDK.<static>` methods, and
package-level functions as `module.<name>`) and a Python one (instance attributes, properties
and `cached_property` accessors, class methods). TS names map to Python segment by segment:
camelCase → snake_case (`getHRHome` → `get_hr_home`), Python keywords get a trailing `_`
(`as` → `as_`). It reports:

- (a) TS methods missing in Python — fails;
- (b) Python methods with no TS counterpart — fails;
- (c) TS methods that no case calls (a case's `js.call` and `js.via` steps count) — fails unless
  `--report-only`.

Long lists are summarized per top-level accessor; `--list` prints them all, `--prefix core.`
restricts the report to one area. `node contract/surface/ts_diff.mjs <spec>` prints, as
Markdown, the methods added/removed between the pinned TS SDK and another version.

## CI

- `.github/workflows/test.yml`, job `contract`: Python runner, TS runner (pinned) and
  surface check on every push/PR.
- `.github/workflows/contract-weekly.yml`: the same against `@sesamehr/sdk@beta` (or the
  version given to `workflow_dispatch`) every Monday, with the TS drift in the job summary.
  When it fails on a new TS release: update the pin (`npm install --prefix contract/js
  @sesamehr/sdk@<version> --save-exact`), then port the change or record a divergence.

## Known divergences and exclusions

- `known-divergences/<area>.json` (one file per area, merged by both runners):
  `{"<case id>": {"side": "js" | "py", "reason": "...", "ticket": "..."}}`.
  The case is expected to FAIL on that side (a known bug, e.g. the TS beta not unwrapping BI's
  `{data, meta}`). The runner reports it as an expected failure, and fails loudly when it starts
  passing, so the entry gets removed.
- `exclusions.json`: `{"<path>": "<reason>"}` for the surface check. Plain keys are TS paths
  with no Python counterpart on purpose (PARITY.md idioms: OAuth helpers), e.g.
  `SesameSDK.fromCredentials`, `module.configFromCredentials`; they also need no case. Keys
  prefixed `py:` are Python-only paths (`py:close`). Keys prefixed `nocase:` exist on both
  sides but cannot be an HTTP case (pure helpers such as `module.withRetry`); they are only
  exempt from the coverage check. Keys may be `fnmatch` globs
  (`core.legacy.*`). Entries that match nothing are reported as warnings.
