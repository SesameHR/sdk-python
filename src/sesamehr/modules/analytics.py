"""Cross-employee BI analytics — port of `src/modules/analytics.ts` (TS SDK 0.8.0-beta.10).

Every method sends one report-query to the BI gateway through :class:`BiClient` and
post-processes the raw rows client-side exactly like the TS module (cancellation
resolution, dedupe, manager merge, folding, small-group suppression). The helpers at
the top reproduce the JavaScript semantics those steps rely on (`String()`,
`Number()`, `trim()`, `Date.parse`, `<` on strings, `Math.round`) so both SDKs return
the same values for the same rows.
"""

from __future__ import annotations

import datetime as _dt
import json
import math
import re
import unicodedata
from collections.abc import Callable
from functools import cmp_to_key
from typing import Any, Literal

from .._base import SesameModel
from ..bi import BiClient, BiQuery
from ..errors import SesameError

# ---------------------------------------------------------------------------
# Public constants and literal types
# ---------------------------------------------------------------------------

MIN_GROUP_SIZE = 3
"""Below this many people, `workforce_demographics` withholds age statistics and folds a
nationality into `PROFILE_OTHERS_LABEL` (MCP `Aggregator::MIN_GROUP_FOR_AGE_STATS`)."""

PROFILE_OTHERS_LABEL = "(others)"
"""Bucket holding nationalities below the minimum group size in `WorkforceDemographics`."""

PROFILE_BLANK_LABEL = "(sin informar)"
"""Bucket holding blank values in `profile_distribution` / `workforce_demographics`."""

DayOffRequestType = Literal["create", "cancel", "delete", "edit"]
DayOffRequestStatus = Literal["pending", "accepted", "rejected", "cancelled", "by_admin"]
DayOffTimeType = Literal["full_day", "half_day", "partial_day"]
DayOffKind = Literal["vacation", "absence", "any"]
# Same literal values as TS (they are data, echoed back in `missing`, not identifiers).
EmployeeProfileField = Literal[
    "emergencyPhone", "personalEmail", "address", "city", "province", "country", "nationality", "maritalStatus"
]
ProfileDistributionField = Literal["city", "province", "country", "nationality", "maritalStatus"]
CheckTypeFilter = Literal["work", "pause", "absence", "all"]

Number = int | float

# Row cap used when the caller does not pass `limit`: the BI engine's practical
# per-request ceiling (BiClient's own default of 50 would silently truncate).
_DEFAULT_LIMIT = 50_000

# Statuses whose `delete` request cancels a vacation day (`by_admin` = admin-made, shown as accepted).
_CANCELLING_STATUSES = ("accepted", "by_admin")

_REQUEST_DATE_FIELDS = {
    "created_at": "schedule_context_day_off_request.created_at",
    "resolved_at": "schedule_context_day_off_request.resolved_at",
}

# `zip` and `professional_category` are deliberately absent (see the TS docs: one bad
# column empties the whole query).
_PROFILE_COLUMNS = {
    "emergencyPhone": "emergency_phone",
    "personalEmail": "personal_email",
    "address": "address",
    "city": "city",
    "province": "province",
    "country": "country",
    "nationality": "nationality",
    "maritalStatus": "marital_status",
}

_DISTRIBUTION_FIELDS = frozenset({"city", "province", "country", "nationality", "maritalStatus"})

_ACTIVE = {"field": "core_context_employee.status", "operator": "=", "value": "active"}

# ---------------------------------------------------------------------------
# Response models
# ---------------------------------------------------------------------------


class VacationDayOff(SesameModel):
    """One vacation day of one employee. `start_time`/`end_time` are only set with `include_times`."""

    employee_id: str | None = None
    date: str | None = None
    time_type: str | None = None
    vacation_type: str | None = None
    start_time: str | None = None
    end_time: str | None = None


class DayOffRequestRow(SesameModel):
    """One day-off request, deduplicated by `request_id` with its manager names merged."""

    request_id: str | None = None
    employee_id: str | None = None
    status: str | None = None
    type: str | None = None
    comment: str | None = None
    resolution_comment: str | None = None
    has_document: bool | None = None
    created_at: str | None = None
    updated_at: str | None = None
    resolved_at: str | None = None
    auto_accepted_by_executor: bool | None = None
    manager_names: list[str] | None = None
    vacation_type: str | None = None
    # Private absence type names are masked (None) for anyone but the request's employee.
    absence_type: str | None = None
    absence_type_private: bool | None = None
    start_date: str | None = None
    end_date: str | None = None
    days: Number | None = None


class DailyShiftDay(SesameModel):
    """One (employee, day) summary of worked time and the formal pauses taken."""

    employee_id: str | None = None
    date: str | None = None
    work_seconds: Number | None = None
    longest_session_seconds: Number | None = None
    work_segments: Number | None = None
    open_sessions: Number | None = None
    last_check_out: str | None = None
    breaks_taken: dict[str, Number] | None = None


class EmployeeProfileCompleteness(SesameModel):
    """Which profile fields an active employee has not filled in. Values are never returned."""

    employee_id: str | None = None
    missing: list[str] | None = None


class ProfileDistributionEntry(SesameModel):
    value: str | None = None
    count: Number | None = None


class AgeBucket(SesameModel):
    label: str | None = None
    count: Number | None = None


class WorkforceDemographics(SesameModel):
    """Aggregate demographics of the active workforce. No per-person birthday or nationality."""

    headcount: int | None = None
    with_birthday: int | None = None
    age_stats_withheld: bool | None = None
    average_age: Number | None = None
    median_age: Number | None = None
    age_buckets: list[AgeBucket] | None = None
    nationalities: list[ProfileDistributionEntry] | None = None


class EmployeesByRoleRow(SesameModel):
    """Head count per role name (TS `NamedCount<'role'>`)."""

    role: str | None = None
    count: Number | None = None


class EmployeesByGroupRow(SesameModel):
    """Head count per group name (TS `NamedCount<'group'>`)."""

    group: str | None = None
    count: Number | None = None


class CompanyInfo(SesameModel):
    name: str | None = None
    vat: str | None = None
    address: str | None = None
    city: str | None = None
    zip: str | None = None
    phone: str | None = None


class ChecksByDeviceRow(SesameModel):
    device: str | None = None
    office: str | None = None
    count: Number | None = None


class ChecksByOfficeRow(SesameModel):
    """`office=None` also holds still-open checks when `direction="out"`."""

    office: str | None = None
    count: Number | None = None


class ChecksByWorkCheckTypeRow(SesameModel):
    work_check_type: str | None = None
    count: Number | None = None


class ScheduleTemplateRow(SesameModel):
    """One (template, weekday range) pair."""

    name: str | None = None
    schedule_range: str | None = None
    weekday: str | None = None
    start_time: str | None = None
    end_time: str | None = None


# ---------------------------------------------------------------------------
# JavaScript semantics the TS post-processing relies on
# ---------------------------------------------------------------------------

# String.prototype.trim: ECMAScript WhiteSpace + LineTerminator (not str.strip's set).
_JS_WHITESPACE = (
    "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008"
    "\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)
_JS_DECIMAL = re.compile(r"[+-]?(?:Infinity|(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)")
_JS_PREFIXED = re.compile(r"0([xXoObB])([0-9a-fA-F]+)")
_DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
_DATE_PREFIX = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_INSTANT = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})"
    r"(?:[T ]([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\.([0-9]+))?)?)?"
    r"(Z|[+-][0-9]{2}:?[0-9]{2})?"
)
_COMBINING_MARKS = re.compile("[\u0300-\u036f]")

# Marks a key TS would leave `undefined` (dropped by JSON.stringify, so absent from the model).
_UNDEFINED: Any = object()


def _trim(value: str) -> str:
    return value.strip(_JS_WHITESPACE)


def _js_string(value: Any) -> str:
    """`String(value)` for the JSON values the engine can return."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        if value.is_integer() and abs(value) < 1e21:
            return str(int(value))
        return repr(value)
    if isinstance(value, (list, tuple)):
        return ",".join("" if item is None else _js_string(item) for item in value)
    if isinstance(value, dict):
        return "[object Object]"
    return str(value)


def _tidy(value: float) -> Number:
    """A JS number as Python: integral finite values as int (`5`, not `5.0`)."""
    if math.isfinite(value) and value.is_integer():
        return int(value)
    return value


def _to_number(value: Any) -> Number:
    """`Number(value ?? 0)`: numeric strings are parsed, anything unparsable is NaN."""
    if value is None:
        return 0
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return _tidy(value)
    if isinstance(value, str):
        text = _trim(value)
        if text == "":
            return 0
        prefixed = _JS_PREFIXED.fullmatch(text)
        if prefixed:
            base = {"x": 16, "o": 8, "b": 2}[prefixed.group(1).lower()]
            try:
                return int(prefixed.group(2), base)
            except ValueError:
                return math.nan
        if _JS_DECIMAL.fullmatch(text):
            return _tidy(float(text))
        return math.nan
    if isinstance(value, (list, tuple)):
        return _to_number(_js_string(value))
    return math.nan


def _js_max(a: Number, b: Number) -> Number:
    """`Math.max(a, b)`: NaN wins."""
    if math.isnan(a) or math.isnan(b):
        return math.nan
    return max(a, b)


def _js_round(value: float) -> int:
    """`Math.round`: halves round towards +Infinity (Python's `round` is half-to-even)."""
    floor = math.floor(value)
    return floor + 1 if value - floor >= 0.5 else floor


def _to_bool(value: Any) -> bool:
    """PHP-style truthiness for flag columns that may arrive as `true`/`1`/`'1'`."""
    if value is True:
        return True
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value == 1
    return isinstance(value, str) and value in ("1", "true")


def _null_if_blank(value: Any) -> str | None:
    """Blank (`''`, whitespace) or missing values become None; anything else its `String()`."""
    if value is None:
        return None
    text = _js_string(value)
    return None if _trim(text) == "" else text


def _utf16(value: str) -> bytes:
    return value.encode("utf-16-be", "surrogatepass")


def _js_compare(a: Any, b: Any) -> int:
    """`a < b ? -1 : a > b ? 1 : 0` for the strings/numbers the rows carry (UTF-16 order)."""
    if isinstance(a, str) and isinstance(b, str):
        ka, kb = _utf16(a), _utf16(b)
        return -1 if ka < kb else 1 if ka > kb else 0
    numeric = (int, float)
    if isinstance(a, numeric) and isinstance(b, numeric) and not isinstance(a, bool) and not isinstance(b, bool):
        return -1 if a < b else 1 if a > b else 0
    return 0


def _by_date_then_employee(a: dict[str, Any], b: dict[str, Any]) -> int:
    return _js_compare(a.get("date"), b.get("date")) or _js_compare(a.get("employeeId"), b.get("employeeId"))


def _json_key(*parts: Any) -> str:
    """`JSON.stringify([...])` as a dict key (missing values are null, like `undefined` in arrays)."""
    return json.dumps(list(parts), ensure_ascii=False, separators=(",", ":"))


def _identity_key(value: Any) -> Any:
    """Set/Map key with SameValueZero semantics: objects compare by identity."""
    return ("__object__", id(value)) if isinstance(value, (list, dict)) else value


def _defined(values: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in values.items() if value is not _UNDEFINED}


def _parse_date(value: Any) -> _dt.date:
    """A real calendar date written as `YYYY-MM-DD`; raises SesameError otherwise."""
    match = _DATE.fullmatch(value) if isinstance(value, str) else None
    if match:
        year, month, day = (int(group) for group in match.groups())
        # `Date.UTC` maps years 0-99 to 1900-1999, so TS rejects them.
        if year >= 100:
            try:
                return _dt.date(year, month, day)
            except ValueError:
                pass
    raise SesameError(f'Invalid date "{value}" — expected a real calendar date as YYYY-MM-DD')


def _next_day(value: str) -> str:
    """`YYYY-MM-DD` of the day after `value`. Raises on a malformed or impossible date."""
    day = _parse_date(value)
    if day == _dt.date.max:
        # What `toISOString().slice(0, 10)` yields for 10000-01-01.
        return "+010000-01"
    return (day + _dt.timedelta(days=1)).isoformat()


def _date_parse(value: str) -> float | None:
    """`Date.parse` for the ISO-like timestamps the engine returns; None where JS gives NaN.

    Date-only strings are UTC; date-times without an offset are local time; fractions
    are cut to milliseconds, as in JS.
    """
    match = _INSTANT.fullmatch(value)
    if not match:
        return None
    year, month, day, hour, minute, second, fraction, offset = match.groups()
    try:
        moment = _dt.datetime(
            int(year),
            int(month),
            int(day),
            int(hour or 0),
            int(minute or 0),
            int(second or 0),
            int(((fraction or "") + "000")[:3]) * 1000,
        )
    except ValueError:
        return None
    if offset is not None:
        if offset == "Z":
            zone = _dt.timezone.utc
        else:
            digits = offset[1:].replace(":", "")
            delta = _dt.timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))
            zone = _dt.timezone(delta if offset[0] == "+" else -delta)
        moment = moment.replace(tzinfo=zone)
    elif hour is None:
        moment = moment.replace(tzinfo=_dt.timezone.utc)
    try:
        return moment.timestamp() * 1000
    except (OverflowError, OSError, ValueError):
        return None


def _is_later_instant(a: str, b: str) -> bool:
    """`a` is later than `b`, as instants when both parse, else in string order."""
    ta, tb = _date_parse(a), _date_parse(b)
    if ta is None or tb is None:
        return _js_compare(a, b) > 0
    return ta > tb


def _fold_key(value: str) -> str:
    """`lower(ascii(trim(value)))`: the key under which spelling variants are merged."""
    return _COMBINING_MARKS.sub("", unicodedata.normalize("NFD", _trim(value))).lower()


def _fold_contains(haystack: Any, needle: str) -> bool:
    return isinstance(haystack, str) and _fold_key(needle) in _fold_key(haystack)


def _fold_counts(values: list[str | None]) -> list[dict[str, Any]]:
    """Counts values folding case/accent variants; the most frequent spelling wins (first seen on ties)."""
    groups: dict[str, tuple[list[int], dict[str, int]]] = {}
    for value in values:
        clean = None if value is None else _trim(value)
        key = "" if clean is None or clean == "" else _fold_key(clean)
        label = PROFILE_BLANK_LABEL if key == "" or clean is None else clean
        counter, spellings = groups.setdefault(key, ([0], {}))
        counter[0] += 1
        spellings[label] = spellings.get(label, 0) + 1
    out: list[dict[str, Any]] = []
    for counter, spellings in groups.values():
        best, best_n = "", -1
        for spelling, n in spellings.items():
            if n > best_n:
                best, best_n = spelling, n
        out.append({"value": best, "count": counter[0]})
    return sorted(out, key=cmp_to_key(_by_count_then_value))


def _by_count_then_value(a: dict[str, Any], b: dict[str, Any]) -> int:
    return (b["count"] - a["count"]) or _js_compare(a["value"], b["value"])


def _reject_constant(name: str) -> Any:
    # JSON.parse rejects NaN/Infinity; json.loads would accept them.
    raise ValueError(name)


def _nationality_values(raw: Any) -> list[str]:
    """Distinct upper-cased codes of a JSON-list nationality (`'["ES"],["ES","IT"]'`);
    any other non-blank value as one plain string; blank → []."""
    clean = _null_if_blank(raw)
    if clean is None:
        return []
    if not clean.startswith("["):
        return [clean]
    try:
        decoded = json.loads(f"[{clean}]", parse_constant=_reject_constant)
    except (ValueError, RecursionError):
        return [clean]
    codes: dict[str, None] = {}

    def walk(item: Any) -> None:
        if isinstance(item, list):
            for child in item:
                walk(child)
        elif isinstance(item, str) and _trim(item) != "":
            codes[_trim(item).upper()] = None

    walk(decoded)
    return list(codes)


def _nationality_counts(rows: list[dict[str, Any]], column: str) -> list[dict[str, Any]]:
    values: list[str | None] = []
    for row in rows:
        found = _nationality_values(row.get(column))
        values.extend(found if found else [None])
    return _fold_counts(values)


def _age_at(birthday: _dt.date, ref: _dt.date) -> int:
    age = ref.year - birthday.year
    if (ref.month, ref.day) < (birthday.month, birthday.day):
        age -= 1
    return age


def _dedupe_by_employee(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keeps the first row per `employee_id`."""
    seen: set[Any] = set()
    out = []
    for row in rows:
        key = _identity_key(row.get("employee_id"))
        if key not in seen:
            seen.add(key)
            out.append(row)
    return out


def _unwrap_rows(raw: Any, limit: int) -> list[dict[str, Any]]:
    """Rows of a v1 bare list or a v2 `{data, meta}` envelope; refuses a truncated result.

    `meta.hasMore is True` means the engine stopped at `limit`: the methods post-process
    raw rows, so a partial set would be silently wrong. Any other shape gives [].
    """
    if isinstance(raw, list):
        return raw
    if not isinstance(raw, dict):
        return []
    meta = raw.get("meta")
    if isinstance(meta, dict) and meta.get("hasMore") is True:
        raise SesameError(
            f"BI result truncated: more than {limit} rows match. "
            "Narrow the filters (date range, employee_ids) or raise `limit`."
        )
    data = raw.get("data")
    return data if isinstance(data, list) else []


def _plain_fields(select: list[dict[str, Any]]) -> list[str]:
    """Group-by columns of a select list: every non-aggregated field."""
    return [item["field"] for item in select if not item.get("aggregate")]


def _employee_in(employee_ids: list[str]) -> dict[str, Any]:
    return {"field": "core_context_employee.id", "operator": "IN", "value": list(employee_ids)}


def _is_empty(values: list[Any] | None) -> bool:
    """TS `values?.length === 0`: given and empty (None means "not given")."""
    return values is not None and len(values) == 0


def _profile_column(field: Any) -> str:
    column = _PROFILE_COLUMNS.get(field) if isinstance(field, str) else None
    if not column:
        raise SesameError(f'Unsupported profile field "{field}"')
    return column


def _is_positive_integer(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, float) and not value.is_integer():
        return False
    return value >= 1


def _today_utc() -> str:
    return _dt.datetime.now(_dt.timezone.utc).date().isoformat()


# ---------------------------------------------------------------------------
# Module
# ---------------------------------------------------------------------------


class AnalyticsModule:
    """Typed reads over BI tables with no REST equivalent (or only a manager-scoped,
    paginated one).

    Every method sends one query to `POST {bi_base_url}/analytics/report-query`.
    Rows are scoped by the BI engine to what the token may see; the SDK neither
    enforces nor bypasses that. Engine quirks are handled here: aggregates inflate when
    grouping by joined columns, so raw rows plus `group_by` are selected and deduplicated
    client-side, and only `IS NOT NULL` on joined `.id` columns is pushed upstream.
    Every method raises :class:`SesameError` instead of returning a result truncated at
    `limit` (default 50 000 rows).
    """

    def __init__(self, bi: BiClient, employee_id: str | None = None) -> None:
        self._bi = bi
        # The session employee sees the names of their own private absence types.
        self._employee_id = employee_id

    def _rows(self, query: dict[str, Any]) -> list[dict[str, Any]]:
        limit = query["limit"]
        return _unwrap_rows(self._bi.query_raw(BiQuery.model_validate(query)), limit)

    # --- BI: schedule_context_day_off ⋈ schedule_context_vacation_type ---

    def vacation_days_off(
        self,
        from_: str,
        to: str,
        *,
        employee_ids: list[str] | None = None,
        statuses: list[DayOffRequestStatus] | None = None,
        include_times: bool = False,
        limit: int | None = None,
    ) -> list[VacationDayOff]:
        """Vacation days off, one row per (employee, day), across employees.

        `from_`/`to` are inclusive `YYYY-MM-DD` dates. `statuses` defaults to
        `["accepted"]`; pass `["accepted", "by_admin"]` to include days an admin booked
        directly. The query always also fetches `accepted`/`by_admin` rows: an accepted
        (or by_admin) `delete` request cancels its (employee, date, vacation policy); a
        pending one does not. Rows differing only by request type/status are collapsed,
        then sorted by date and employee.

        Returns [] without a gateway call when `employee_ids` or `statuses` is empty.
        Raises SesameError for a bad date or a truncated result.
        """
        if _is_empty(employee_ids):
            return []
        wanted_statuses = list(statuses) if statuses is not None else ["accepted"]
        if not wanted_statuses:
            return []
        # Validate before building anything, so a bad date never reaches the gateway.
        _parse_date(from_)
        _parse_date(to)

        fetched_statuses = list(dict.fromkeys([*wanted_statuses, *_CANCELLING_STATUSES]))
        select: list[dict[str, Any]] = [
            {"field": "core_context_employee.id", "alias": "employeeId"},
            {"field": "schedule_context_day_off.date", "alias": "date"},
            {"field": "schedule_context_day_off.day_off_time_type", "alias": "timeType"},
            {"field": "schedule_context_vacation_type.name", "alias": "vacationType"},
            {"field": "schedule_context_day_off_request.type", "alias": "requestType"},
            {"field": "schedule_context_day_off_request.status", "alias": "requestStatus"},
        ]
        if include_times:
            select.append({"field": "schedule_context_day_off.start_time", "alias": "startTime"})
            select.append({"field": "schedule_context_day_off.end_time", "alias": "endTime"})

        where: list[dict[str, Any]] = [
            {"field": "schedule_context_day_off.date", "operator": ">=", "value": from_},
            {"field": "schedule_context_day_off.date", "operator": "<=", "value": to},
            {"field": "schedule_context_day_off_request.status", "operator": "IN", "value": fetched_statuses},
        ]
        if employee_ids:
            where.append(_employee_in(employee_ids))
        # Structural "this day is a vacation" filter; IS NOT NULL takes no operand.
        where.append({"field": "schedule_context_vacation_type.id", "operator": "IS NOT NULL"})

        rows = self._rows(
            {
                "from": "schedule_context_day_off",
                "select": select,
                "where": where,
                "group_by": _plain_fields(select),
                "limit": limit if limit is not None else _DEFAULT_LIMIT,
            }
        )
        with_times = include_times is True

        # One vacation day = (employee, date, vacation policy); a blank policy counts as one policy.
        def day_key(row: dict[str, Any]) -> str:
            return _json_key(row.get("employeeId"), row.get("date"), _null_if_blank(row.get("vacationType")))

        cancelled = {
            day_key(row)
            for row in rows
            if row.get("requestType") == "delete" and row.get("requestStatus") in _CANCELLING_STATUSES
        }

        wanted = set(wanted_statuses)
        seen: set[str] = set()
        result: list[dict[str, Any]] = []
        for row in rows:
            # A cancellation row is never a vacation day itself.
            if row.get("requestType") == "delete":
                continue
            status = row.get("requestStatus")
            if status is None or status not in wanted:
                continue
            if day_key(row) in cancelled:
                continue
            out = {
                "employeeId": row.get("employeeId", _UNDEFINED),
                "date": row.get("date", _UNDEFINED),
                "timeType": row.get("timeType"),
                "vacationType": row.get("vacationType"),
            }
            if with_times:
                out["startTime"] = row.get("startTime")
                out["endTime"] = row.get("endTime")
            # The group-by minus request type/status: a create/edit chain is one vacation day.
            key = _json_key(
                row.get("employeeId"),
                row.get("date"),
                out["vacationType"],
                out["timeType"],
                out.get("startTime"),
                out.get("endTime"),
            )
            if key in seen:
                continue
            seen.add(key)
            result.append(out)

        result.sort(key=cmp_to_key(_by_date_then_employee))
        return [VacationDayOff.model_validate(_defined(item)) for item in result]

    # --- BI: schedule_context_day_off_request ---

    def day_off_requests(
        self,
        *,
        kind: DayOffKind | None = None,
        status: DayOffRequestStatus | None = None,
        date_field: Literal["created_at", "resolved_at"] | None = None,
        from_date: str | None = None,
        to_date: str | None = None,
        employee_ids: list[str] | None = None,
        request_ids: list[str] | None = None,
        limit: int | None = None,
    ) -> list[DayOffRequestRow]:
        """Day-off requests (vacation and/or absence), one row per request with its first
        and last day and day count.

        `kind` (default `"vacation"`) maps to `IS NOT NULL` on the vacation or absence
        type id; `"any"` sends neither. `status` is a strict `=`. `from_date` is an
        inclusive bound on `date_field` (default `created_at`); `to_date` is sent as the
        exclusive next-day midnight. Rows are deduplicated by request id and their manager
        names merged; private absence type names of other employees are masked. Order is
        the engine's.

        Returns [] without a gateway call when `employee_ids` or `request_ids` is empty.
        Raises SesameError for a bad date or a truncated result.
        """
        if _is_empty(employee_ids) or _is_empty(request_ids):
            return []
        # Validate before building anything, so a bad date never reaches the gateway.
        if from_date is not None:
            _parse_date(from_date)
        to_exclusive = _next_day(to_date) if to_date is not None else None
        date_column = _REQUEST_DATE_FIELDS.get(date_field if date_field is not None else "created_at")
        if date_column is None:
            # TS rejects this at compile time (the type is a union of the two columns).
            raise SesameError(f'Unsupported date_field "{date_field}"')

        select: list[dict[str, Any]] = [
            {"field": "schedule_context_day_off_request.id", "alias": "requestId"},
            {"field": "core_context_employee.id", "alias": "employeeId"},
            {"field": "schedule_context_day_off_request.status", "alias": "status"},
            {"field": "schedule_context_day_off_request.type", "alias": "type"},
            {"field": "schedule_context_day_off_request.comment", "alias": "comment"},
            {"field": "schedule_context_day_off_request.resolution_comment", "alias": "resolutionComment"},
            {"field": "schedule_context_day_off_request.has_document", "alias": "hasDocument"},
            {"field": "schedule_context_day_off_request.created_at", "alias": "createdAt"},
            {"field": "schedule_context_day_off_request.updated_at", "alias": "updatedAt"},
            {"field": "schedule_context_day_off_request.resolved_at", "alias": "resolvedAt"},
            {"field": "schedule_context_day_off_request.auto_accepted_by_executor", "alias": "autoAcceptedByExecutor"},
            {"field": "schedule_context_day_off_request_manager.name", "alias": "managerName"},
            {"field": "schedule_context_vacation_type.name", "alias": "vacationType"},
            {"field": "schedule_context_absence_type.name", "alias": "absenceType"},
            {"field": "schedule_context_absence_type.type", "alias": "absencePrivacy"},
            {"field": "schedule_context_day_off.date", "alias": "startDate", "aggregate": "MIN"},
            {"field": "schedule_context_day_off.date", "alias": "endDate", "aggregate": "MAX"},
            {"field": "schedule_context_day_off.date", "alias": "days", "aggregate": "COUNT"},
        ]

        where: list[dict[str, Any]] = []
        chosen_kind = kind if kind is not None else "vacation"
        if chosen_kind == "vacation":
            where.append({"field": "schedule_context_vacation_type.id", "operator": "IS NOT NULL"})
        elif chosen_kind == "absence":
            where.append({"field": "schedule_context_absence_type.id", "operator": "IS NOT NULL"})
        if status is not None:
            where.append({"field": "schedule_context_day_off_request.status", "operator": "=", "value": status})
        if from_date is not None:
            where.append({"field": date_column, "operator": ">=", "value": from_date})
        if to_exclusive is not None:
            where.append({"field": date_column, "operator": "<", "value": to_exclusive})
        if employee_ids:
            where.append(_employee_in(employee_ids))
        if request_ids:
            where.append({"field": "schedule_context_day_off_request.id", "operator": "IN", "value": list(request_ids)})

        rows = self._rows(
            {
                "from": "schedule_context_day_off_request",
                "select": select,
                "where": where,
                "group_by": _plain_fields(select),
                "limit": limit if limit is not None else _DEFAULT_LIMIT,
            }
        )

        by_request: dict[Any, dict[str, Any]] = {}
        for row in rows:
            manager = _null_if_blank(row.get("managerName"))
            request_key = _identity_key(row.get("requestId"))
            existing = by_request.get(request_key)
            if existing is not None:
                if manager is not None and manager not in existing["managerNames"]:
                    existing["managerNames"].append(manager)
                continue

            start_date = _null_if_blank(row.get("startDate"))
            by_request[request_key] = {
                "requestId": row.get("requestId", _UNDEFINED),
                "employeeId": row.get("employeeId", _UNDEFINED),
                "status": row.get("status", _UNDEFINED),
                "type": row.get("type", _UNDEFINED),
                "comment": _null_if_blank(row.get("comment")),
                "resolutionComment": _null_if_blank(row.get("resolutionComment")),
                "hasDocument": _to_bool(row.get("hasDocument")),
                "createdAt": row.get("createdAt", _UNDEFINED),
                "updatedAt": row.get("updatedAt"),
                "resolvedAt": row.get("resolvedAt"),
                "autoAcceptedByExecutor": _to_bool(row.get("autoAcceptedByExecutor")),
                "managerNames": [] if manager is None else [manager],
                "vacationType": _null_if_blank(row.get("vacationType")),
                **self._mask_absence_type(row),
                "startDate": start_date,
                # The three date measures go null together: "not available", never "0 days".
                "endDate": None if start_date is None else _null_if_blank(row.get("endDate")),
                "days": None if start_date is None else _to_number(row.get("days")),
            }
        return [DayOffRequestRow.model_validate(_defined(item)) for item in by_request.values()]

    def _mask_absence_type(self, row: dict[str, Any]) -> dict[str, Any]:
        """Private absence type names are visible only to the employee the absence belongs to."""
        is_private = row.get("absencePrivacy") == "private"
        hidden = is_private and row.get("employeeId") != self._employee_id
        return {
            "absenceType": None if hidden else _null_if_blank(row.get("absenceType")),
            "absenceTypePrivate": is_private,
        }

    # --- BI: schedule_context_check ⋈ schedule_context_work_break ---

    def daily_shifts(
        self,
        from_: str,
        to: str,
        *,
        employee_ids: list[str] | None = None,
        limit: int | None = None,
    ) -> list[DailyShiftDay]:
        """Per (employee, day) work and pause summary across employees (MCP `daily_shifts`).

        Groups by employee, date, check type and break name upstream, then collapses to
        one row per (employee, day), sorted by date and employee. Scope is NOT verified:
        with an admin token and no `employee_ids` it returns every employee's work times;
        pass `employee_ids` to bound audience and cost (ranges over ~7 days without it risk
        a gateway timeout).

        Returns [] without a gateway call when `employee_ids` is empty. Raises SesameError
        for a bad date or a truncated result.
        """
        if _is_empty(employee_ids):
            return []
        _parse_date(from_)
        _parse_date(to)

        select: list[dict[str, Any]] = [
            {"field": "core_context_employee.id", "alias": "employee_id"},
            {"field": "schedule_context_check.date", "alias": "date"},
            {"field": "schedule_context_check.type", "alias": "type"},
            {"field": "schedule_context_work_break.name", "alias": "break_name"},
            {"field": "schedule_context_check.seconds_worked", "alias": "longest_session_seconds", "aggregate": "MAX"},
            {"field": "schedule_context_check.accumulated_seconds", "alias": "total_seconds", "aggregate": "SUM"},
            {"field": "schedule_context_check.accumulated_seconds", "alias": "count", "aggregate": "COUNT"},
            {"field": "schedule_context_check.check_out_check_datetime", "alias": "last_check_out", "aggregate": "MAX"},
            {"field": "schedule_context_check.check_out_check_datetime", "alias": "closed_count", "aggregate": "COUNT"},
        ]
        where: list[dict[str, Any]] = [
            {"field": "schedule_context_check.date", "operator": ">=", "value": from_},
            {"field": "schedule_context_check.date", "operator": "<=", "value": to},
        ]
        if employee_ids:
            where.append(_employee_in(employee_ids))

        rows = self._rows(
            {
                "from": "schedule_context_check",
                "select": select,
                "where": where,
                "group_by": _plain_fields(select),
                "limit": limit if limit is not None else _DEFAULT_LIMIT,
            }
        )

        buckets: dict[str, dict[str, Any]] = {}
        for row in rows:
            key = _json_key(row.get("employee_id"), row.get("date"))
            day = buckets.get(key)
            if day is None:
                day = {
                    "employeeId": row.get("employee_id", _UNDEFINED),
                    "date": row.get("date", _UNDEFINED),
                    "workSeconds": 0,
                    "longestSessionSeconds": 0,
                    "workSegments": 0,
                    "openSessions": 0,
                    "lastCheckOut": None,
                    "breaksTaken": {},
                }
                buckets[key] = day
            raw_type = row.get("type")
            check_type = _js_string("" if raw_type is None else raw_type).lower()
            count = _to_number(row.get("count"))
            if check_type == "work":
                day["workSeconds"] += _to_number(row.get("total_seconds"))
                day["longestSessionSeconds"] = _js_max(
                    day["longestSessionSeconds"], _to_number(row.get("longest_session_seconds"))
                )
                day["workSegments"] += count
                closed_raw = row.get("closed_count")
                closed = count if closed_raw is None else _to_number(closed_raw)
                day["openSessions"] += _js_max(0, count - closed)
                check_out = _null_if_blank(row.get("last_check_out"))
                if check_out is not None and (
                    day["lastCheckOut"] is None or _is_later_instant(check_out, day["lastCheckOut"])
                ):
                    day["lastCheckOut"] = check_out
            elif check_type == "pause":
                raw_name = row.get("break_name")
                name = _trim("" if raw_name is None else raw_name)
                if name != "":
                    day["breaksTaken"][name] = day["breaksTaken"].get(name, 0) + count

        ordered = sorted(buckets.values(), key=cmp_to_key(_by_date_then_employee))
        return [DailyShiftDay.model_validate(_defined(item)) for item in ordered]

    # --- BI: core_context_employee ⋈ core_context_employee_profile ---

    def employee_profile_completeness(
        self,
        *,
        fields: list[EmployeeProfileField] | None = None,
        employee_ids: list[str] | None = None,
        limit: int | None = None,
    ) -> list[EmployeeProfileCompleteness]:
        """Which profile fields each active employee has not filled in (never the values).

        `fields` defaults to every `EmployeeProfileField` (TS camelCase values such as
        `"emergencyPhone"`). Null, empty and whitespace-only values count as blank.
        Admin/HR-intended and NOT permission-filtered by the SDK: a non-admin integration
        should pass `employee_ids` limited to employees the caller may see.

        Returns [] without a gateway call when `employee_ids` or `fields` is empty.
        Raises SesameError for an unknown field or a truncated result.
        """
        if _is_empty(employee_ids):
            return []
        chosen = list(fields) if fields is not None else list(_PROFILE_COLUMNS)
        if not chosen:
            return []
        columns = [_profile_column(field) for field in chosen]

        rows = self._profile_rows(columns, employee_ids, limit)
        return [
            EmployeeProfileCompleteness.model_validate(
                _defined(
                    {
                        "employeeId": row.get("employee_id", _UNDEFINED),
                        "missing": [
                            field for field, column in zip(chosen, columns) if _null_if_blank(row.get(column)) is None
                        ],
                    }
                )
            )
            for row in rows
        ]

    def profile_distribution(
        self,
        field: ProfileDistributionField,
        *,
        employee_ids: list[str] | None = None,
        limit: int | None = None,
    ) -> list[ProfileDistributionEntry]:
        """Head count per value of one categorical profile field across active employees.

        Free-text personal fields are rejected. Values are folded by
        `lower(ascii(trim(value)))` showing the most frequent spelling; blanks go to
        `PROFILE_BLANK_LABEL`; `nationality` is parsed as a JSON list (a person with two
        nationalities counts under both). Sorted by count descending, then value. Small
        groups are not folded. Admin/HR-intended; not permission-filtered by the SDK.

        Returns [] without a gateway call when `employee_ids` is empty. Raises
        SesameError for an unsupported field or a truncated result.
        """
        if not isinstance(field, str) or field not in _DISTRIBUTION_FIELDS:
            raise SesameError(f'Unsupported distribution field "{_js_string(field)}"')
        if _is_empty(employee_ids):
            return []
        column = _profile_column(field)
        rows = self._profile_rows([column], employee_ids, limit)
        if field == "nationality":
            entries = _nationality_counts(rows, column)
        else:
            entries = _fold_counts([_null_if_blank(row.get(column)) for row in rows])
        return [ProfileDistributionEntry.model_validate(entry) for entry in entries]

    def workforce_demographics(
        self,
        *,
        department_name: str | None = None,
        office_name: str | None = None,
        min_group_size: int | None = None,
        reference_date: str | None = None,
        limit: int | None = None,
    ) -> WorkforceDemographics:
        """Aggregate demographics of the active workforce: age statistics and nationality counts.

        Deduped by employee, then filtered client-side by `department_name` /
        `office_name` (case/accent-insensitive substring, as the MCP does). Ages are
        completed years at `reference_date` (default: today, UTC). With fewer than
        `min_group_size` (default `MIN_GROUP_SIZE`) birthdays the age statistics are
        withheld; nationalities held by fewer people fold into `PROFILE_OTHERS_LABEL`.
        Admin/HR-intended; not permission-filtered by the SDK.

        Raises SesameError for a bad `reference_date`, a `min_group_size` that is not a
        positive integer, or a truncated result.
        """
        ref = _parse_date(reference_date if reference_date is not None else _today_utc())
        min_group = min_group_size if min_group_size is not None else MIN_GROUP_SIZE
        if not _is_positive_integer(min_group):
            raise SesameError(f"min_group_size must be a positive integer, got {min_group_size!r}")

        query = {
            "from": "core_context_employee",
            "select": [
                {"field": "core_context_employee.id", "alias": "employee_id"},
                {"field": "core_context_employee.birthday", "alias": "birthday"},
                {"field": "core_context_employee_profile.nationality", "alias": "nationality"},
                {"field": "core_context_department.name", "alias": "department"},
                {"field": "core_context_office.name", "alias": "office"},
            ],
            "where": [dict(_ACTIVE)],
            "limit": limit if limit is not None else _DEFAULT_LIMIT,
        }
        rows = [
            row
            for row in _dedupe_by_employee(self._rows(query))
            if (department_name is None or _fold_contains(row.get("department"), department_name))
            and (office_name is None or _fold_contains(row.get("office"), office_name))
        ]

        ages: list[int] = []
        for row in rows:
            match = _DATE_PREFIX.match(_null_if_blank(row.get("birthday")) or "")
            if not match:
                continue
            try:
                birthday = _parse_date(match.group(0))
            except SesameError:
                continue
            age = _age_at(birthday, ref)
            if age >= 0:
                ages.append(age)
        ages.sort()
        n = len(ages)
        withheld = n < min_group
        median: Number | None = None
        average: float | None = None
        if not withheld and n > 0:
            median = ages[(n - 1) // 2] if n % 2 == 1 else (ages[n // 2 - 1] + ages[n // 2]) / 2
            average = _js_round(sum(ages) / n * 10) / 10
        edges: list[tuple[str, Callable[[int], bool]]] = [
            ("<25", lambda age: age < 25),
            ("25-34", lambda age: 25 <= age < 35),
            ("35-44", lambda age: 35 <= age < 45),
            ("45-54", lambda age: 45 <= age < 55),
            ("55+", lambda age: age >= 55),
        ]

        nationalities: list[dict[str, Any]] = []
        others = 0
        for entry in _nationality_counts(rows, "nationality"):
            if entry["value"] != PROFILE_BLANK_LABEL and entry["count"] < min_group:
                others += entry["count"]
            else:
                nationalities.append(entry)
        if others > 0:
            nationalities.append({"value": PROFILE_OTHERS_LABEL, "count": others})

        return WorkforceDemographics.model_validate(
            {
                "headcount": len(rows),
                "withBirthday": n,
                "ageStatsWithheld": withheld,
                "averageAge": average,
                "medianAge": median,
                "ageBuckets": []
                if withheld
                else [{"label": label, "count": sum(1 for age in ages if test(age))} for label, test in edges],
                "nationalities": nationalities,
            }
        )

    # --- BI: core_context_* dimensions of core_context_employee ---
    # UNVERIFIED (applies to this block and the schedule-dimension block below): checked
    # only against the BI catalog dump, not run against a live engine; implicit join paths
    # and the gateway's row-level scoping for non-admin tokens are unknown.

    def employees_by_role(
        self, *, employee_ids: list[str] | None = None, limit: int | None = None
    ) -> list[EmployeesByRoleRow]:
        """UNVERIFIED. Head count of active employees per role name (`COUNT_DISTINCT` of
        employee id grouped by `core_context_role.name`). Small groups are NOT suppressed:
        a count of 1 shows that exactly one person holds that role.

        Returns [] without a gateway call when `employee_ids` is empty.
        """
        rows = self._count_by_dimension("core_context_role.name", employee_ids, limit)
        return [EmployeesByRoleRow.model_validate({"role": name, "count": count}) for name, count in rows]

    def employees_by_group(
        self, *, employee_ids: list[str] | None = None, limit: int | None = None
    ) -> list[EmployeesByGroupRow]:
        """UNVERIFIED. Head count of active employees per `core_context_group.name`. Same
        query shape and caveats as `employees_by_role`."""
        rows = self._count_by_dimension("core_context_group.name", employee_ids, limit)
        return [EmployeesByGroupRow.model_validate({"group": name, "count": count}) for name, count in rows]

    def entity_groups(self, *, limit: int | None = None) -> list[str]:
        """UNVERIFIED. Distinct non-blank entity-group names reachable from the active employees."""
        select = [{"field": "core_context_entity_group.name", "alias": "name"}]
        rows = self._rows(
            {
                "from": "core_context_employee",
                "select": select,
                "where": [dict(_ACTIVE)],
                "group_by": _plain_fields(select),
                "limit": limit if limit is not None else _DEFAULT_LIMIT,
            }
        )
        names: dict[str, None] = {}
        for row in rows:
            name = _null_if_blank(row.get("name"))
            if name is not None:
                names[name] = None
        return list(names)

    def company_info(self) -> list[CompanyInfo]:
        """UNVERIFIED. Every distinct company row the token reaches (name, VAT, address,
        city, zip, phone), anchored on the active employees. A company with no active
        employee is not returned."""
        columns = ("name", "vat", "address", "city", "zip", "phone")
        select = [{"field": f"core_context_company.{column}", "alias": column} for column in columns]
        rows = self._rows(
            {
                "from": "core_context_employee",
                "select": select,
                "where": [dict(_ACTIVE)],
                "group_by": _plain_fields(select),
                "limit": 50,
            }
        )
        return [
            CompanyInfo.model_validate({column: _null_if_blank(row.get(column)) for column in columns})
            for row in rows
        ]

    def _count_by_dimension(
        self, field: str, employee_ids: list[str] | None, limit: int | None
    ) -> list[tuple[str | None, Number]]:
        if _is_empty(employee_ids):
            return []
        select = [
            {"field": field, "alias": "name"},
            {"field": "core_context_employee.id", "alias": "count", "aggregate": "COUNT_DISTINCT"},
        ]
        where: list[dict[str, Any]] = [dict(_ACTIVE)]
        if employee_ids:
            where.append(_employee_in(employee_ids))
        rows = self._rows(
            {
                "from": "core_context_employee",
                "select": select,
                "where": where,
                "group_by": _plain_fields(select),
                "limit": limit if limit is not None else _DEFAULT_LIMIT,
            }
        )
        return [(_null_if_blank(row.get("name")), _to_number(row.get("count"))) for row in rows]

    # --- BI: schedule_context_check dimensions (device, offices, work check type) and templates ---

    def checks_by_device(
        self,
        from_: str,
        to: str,
        *,
        check_type: CheckTypeFilter | None = None,
        employee_ids: list[str] | None = None,
        limit: int | None = None,
    ) -> list[ChecksByDeviceRow]:
        """UNVERIFIED. Check count per check-in device and office between `from_` and `to`
        (inclusive). Only `work` checks by default; `check_type="all"` sends no type filter.

        Returns [] without a gateway call when `employee_ids` is empty. Raises SesameError
        for a bad date or a truncated result.
        """
        rows = self._check_dimension_rows(
            [
                {"field": "schedule_context_check_in_device.name", "alias": "device"},
                {"field": "schedule_context_check_in_office.name", "alias": "office"},
            ],
            from_,
            to,
            check_type,
            employee_ids,
            limit,
        )
        return [
            ChecksByDeviceRow.model_validate(
                {
                    "device": _null_if_blank(row.get("device")),
                    "office": _null_if_blank(row.get("office")),
                    "count": _to_number(row.get("count")),
                }
            )
            for row in rows
        ]

    def checks_by_office(
        self,
        from_: str,
        to: str,
        *,
        direction: Literal["in", "out"] | None = None,
        check_type: CheckTypeFilter | None = None,
        employee_ids: list[str] | None = None,
        limit: int | None = None,
    ) -> list[ChecksByOfficeRow]:
        """UNVERIFIED. Check count per check-in office, or check-out office with
        `direction="out"` (still-open checks then count under `office=None`). Same
        date/empty-list/`check_type` rules as `checks_by_device`."""
        table = "schedule_context_check_out_office" if direction == "out" else "schedule_context_check_in_office"
        rows = self._check_dimension_rows(
            [{"field": f"{table}.name", "alias": "office"}], from_, to, check_type, employee_ids, limit
        )
        return [
            ChecksByOfficeRow.model_validate(
                {"office": _null_if_blank(row.get("office")), "count": _to_number(row.get("count"))}
            )
            for row in rows
        ]

    def checks_by_work_check_type(
        self,
        from_: str,
        to: str,
        *,
        check_type: CheckTypeFilter | None = None,
        employee_ids: list[str] | None = None,
        limit: int | None = None,
    ) -> list[ChecksByWorkCheckTypeRow]:
        """UNVERIFIED. Check count per work check type (`schedule_context_work_check_type.name`).
        Same date/empty-list/`check_type` rules as `checks_by_device`."""
        rows = self._check_dimension_rows(
            [{"field": "schedule_context_work_check_type.name", "alias": "workCheckType"}],
            from_,
            to,
            check_type,
            employee_ids,
            limit,
        )
        return [
            ChecksByWorkCheckTypeRow.model_validate(
                {"workCheckType": _null_if_blank(row.get("workCheckType")), "count": _to_number(row.get("count"))}
            )
            for row in rows
        ]

    def schedule_templates(self, *, limit: int | None = None) -> list[ScheduleTemplateRow]:
        """UNVERIFIED. Schedule templates with their weekday ranges, one row per
        (template, weekday range). Raises SesameError for a truncated result."""
        select = [
            {"field": "schedule_context_schedule_template.name", "alias": "name"},
            {"field": "schedule_context_schedule_template.schedule_range", "alias": "scheduleRange"},
            {"field": "schedule_context_weekday_range.weekday", "alias": "weekday"},
            {"field": "schedule_context_weekday_range.start_time", "alias": "startTime"},
            {"field": "schedule_context_weekday_range.end_time", "alias": "endTime"},
        ]
        rows = self._rows(
            {
                "from": "schedule_context_schedule_template",
                "select": select,
                "where": [],
                "group_by": _plain_fields(select),
                "limit": limit if limit is not None else _DEFAULT_LIMIT,
            }
        )
        aliases = ("name", "scheduleRange", "weekday", "startTime", "endTime")
        return [
            ScheduleTemplateRow.model_validate({alias: _null_if_blank(row.get(alias)) for alias in aliases})
            for row in rows
        ]

    def _check_dimension_rows(
        self,
        dimensions: list[dict[str, Any]],
        from_: str,
        to: str,
        check_type: str | None,
        employee_ids: list[str] | None,
        limit: int | None,
    ) -> list[dict[str, Any]]:
        """`schedule_context_check` grouped by the given dimensions, with a `COUNT` measure aliased `count`."""
        if _is_empty(employee_ids):
            return []
        _parse_date(from_)
        _parse_date(to)
        select = [
            *dimensions,
            {"field": "schedule_context_check.check_in_check_datetime", "alias": "count", "aggregate": "COUNT"},
        ]
        where: list[dict[str, Any]] = [
            {"field": "schedule_context_check.date", "operator": ">=", "value": from_},
            {"field": "schedule_context_check.date", "operator": "<=", "value": to},
        ]
        chosen_type = check_type if check_type is not None else "work"
        if chosen_type != "all":
            where.append({"field": "schedule_context_check.type", "operator": "=", "value": chosen_type})
        if employee_ids:
            where.append(_employee_in(employee_ids))
        return self._rows(
            {
                "from": "schedule_context_check",
                "select": select,
                "where": where,
                "group_by": _plain_fields(select),
                "limit": limit if limit is not None else _DEFAULT_LIMIT,
            }
        )

    def _profile_rows(
        self, columns: list[str], employee_ids: list[str] | None, limit: int | None
    ) -> list[dict[str, Any]]:
        """Active employees with the given profile columns (aliased to the column name), deduped by employee."""
        where: list[dict[str, Any]] = [dict(_ACTIVE)]
        if employee_ids:
            where.append(_employee_in(employee_ids))
        query = {
            "from": "core_context_employee",
            "select": [
                {"field": "core_context_employee.id", "alias": "employee_id"},
                *({"field": f"core_context_employee_profile.{column}", "alias": column} for column in columns),
            ],
            "where": where,
            "limit": limit if limit is not None else _DEFAULT_LIMIT,
        }
        return _dedupe_by_employee(self._rows(query))
