"""Port of src/modules/analytics.test.ts (TS SDK 0.8.0-beta.10)."""

import json
from typing import Any

import httpx
import pytest

from conftest import make_sdk
from sesamehr import SesameError
from sesamehr.bi import BiQuery
from sesamehr.modules.analytics import AnalyticsModule


class FakeBi:
    """Stands in for BiClient: records each query and answers a canned raw body."""

    def __init__(self, result: Any = None) -> None:
        self.result = [] if result is None else result
        self.queries: list[BiQuery] = []

    def query_raw(self, query: BiQuery) -> Any:
        self.queries.append(query)
        return self.result

    @property
    def calls(self) -> int:
        return len(self.queries)

    def last(self) -> dict[str, Any]:
        """The last query as the TS `BiQuery` object literal (only the keys the module set)."""
        return self.queries[-1].model_dump(by_alias=True, exclude_unset=True)


def module(result: Any = None, caller: str | None = None) -> tuple[FakeBi, AnalyticsModule]:
    bi = FakeBi(result)
    return bi, AnalyticsModule(bi, caller)  # type: ignore[arg-type]


def dump(rows: Any) -> Any:
    if isinstance(rows, list):
        return [dump(row) for row in rows]
    return rows.model_dump(by_alias=True, exclude_unset=True)


MAY = ("2026-05-01", "2026-05-31")

# ---------------------------------------------------------------------------
# vacation_days_off
# ---------------------------------------------------------------------------


def test_vacation_days_off_sends_the_exact_query():
    bi, mod = module()
    mod.vacation_days_off(*MAY)
    assert bi.last() == {
        "from": "schedule_context_day_off",
        "select": [
            {"field": "core_context_employee.id", "alias": "employeeId"},
            {"field": "schedule_context_day_off.date", "alias": "date"},
            {"field": "schedule_context_day_off.day_off_time_type", "alias": "timeType"},
            {"field": "schedule_context_vacation_type.name", "alias": "vacationType"},
            {"field": "schedule_context_day_off_request.type", "alias": "requestType"},
            {"field": "schedule_context_day_off_request.status", "alias": "requestStatus"},
        ],
        "where": [
            {"field": "schedule_context_day_off.date", "operator": ">=", "value": "2026-05-01"},
            {"field": "schedule_context_day_off.date", "operator": "<=", "value": "2026-05-31"},
            {"field": "schedule_context_day_off_request.status", "operator": "IN", "value": ["accepted", "by_admin"]},
            {"field": "schedule_context_vacation_type.id", "operator": "IS NOT NULL"},
        ],
        "groupBy": [
            "core_context_employee.id",
            "schedule_context_day_off.date",
            "schedule_context_day_off.day_off_time_type",
            "schedule_context_vacation_type.name",
            "schedule_context_day_off_request.type",
            "schedule_context_day_off_request.status",
        ],
        "limit": 50_000,
    }


def test_vacation_days_off_never_filters_on_type_name_nor_request_type():
    bi, mod = module()
    mod.vacation_days_off(*MAY, employee_ids=["e1"])
    fields = [where["field"] for where in bi.last()["where"]]
    assert "schedule_context_vacation_type.name" not in fields
    assert "schedule_context_day_off_request.type" not in fields


def test_vacation_days_off_always_fetches_cancelling_statuses_after_requested_ones():
    bi, mod = module()
    mod.vacation_days_off(*MAY, statuses=["pending"])
    assert {
        "field": "schedule_context_day_off_request.status",
        "operator": "IN",
        "value": ["pending", "accepted", "by_admin"],
    } in bi.last()["where"]


def test_vacation_days_off_forwards_statuses_and_employee_ids_to_in():
    bi, mod = module()
    mod.vacation_days_off(*MAY, statuses=["accepted", "by_admin"], employee_ids=["e1", "e2"])
    where = bi.last()["where"]
    assert {"field": "schedule_context_day_off_request.status", "operator": "IN", "value": ["accepted", "by_admin"]} in where
    assert {"field": "core_context_employee.id", "operator": "IN", "value": ["e1", "e2"]} in where


def test_vacation_days_off_include_times_selects_and_groups_by_times():
    bi, mod = module()
    mod.vacation_days_off(*MAY, include_times=True)
    query = bi.last()
    assert {"field": "schedule_context_day_off.start_time", "alias": "startTime"} in query["select"]
    assert {"field": "schedule_context_day_off.end_time", "alias": "endTime"} in query["select"]
    assert query["groupBy"] == [item["field"] for item in query["select"]]
    assert len(query["groupBy"]) == 8


def test_vacation_days_off_honours_limit():
    bi, mod = module()
    mod.vacation_days_off(*MAY, limit=123)
    assert bi.last()["limit"] == 123


@pytest.mark.parametrize("kwargs", [{"employee_ids": []}, {"statuses": []}])
def test_vacation_days_off_empty_lists_skip_the_gateway(kwargs):
    bi, mod = module()
    assert mod.vacation_days_off(*MAY, **kwargs) == []
    assert bi.calls == 0


@pytest.mark.parametrize("dates", [("2026-5-1", "2026-05-31"), ("2026-05-01", "2026-02-30"), ("2026-05-01", "")])
def test_vacation_days_off_rejects_malformed_ranges_before_the_gateway(dates):
    bi, mod = module()
    with pytest.raises(SesameError):
        mod.vacation_days_off(*dates)
    assert bi.calls == 0


def test_vacation_days_off_throws_instead_of_returning_a_truncated_result():
    _, mod = module(
        {
            "data": [{"employeeId": "e1", "date": "2026-05-04", "requestType": "create", "requestStatus": "accepted"}],
            "meta": {"currentPage": 1, "perPage": 1, "hasMore": True},
        }
    )
    with pytest.raises(SesameError, match="truncated"):
        mod.vacation_days_off(*MAY, limit=1)


ROW = {"employeeId": "e1", "date": "2026-05-04", "timeType": "full_day", "vacationType": "Sesame Valencia", "requestType": "create", "requestStatus": "accepted"}
EXPECTED_ROW = {"employeeId": "e1", "date": "2026-05-04", "timeType": "full_day", "vacationType": "Sesame Valencia"}


@pytest.mark.parametrize(
    "raw",
    [[ROW], {"data": [ROW], "meta": {"currentPage": 1, "perPage": 50000, "hasMore": False}}],
    ids=["v1-bare-list", "v2-envelope"],
)
def test_vacation_days_off_normalizes_both_envelopes(raw):
    _, mod = module(raw)
    assert dump(mod.vacation_days_off(*MAY)) == [EXPECTED_ROW]


@pytest.mark.parametrize("raw", [None, {}, "nope", {"data": None}])
def test_vacation_days_off_resolves_empty_for_an_unrecognised_envelope(raw):
    bi = FakeBi()
    bi.result = raw
    assert AnalyticsModule(bi).vacation_days_off(*MAY) == []  # type: ignore[arg-type]


def _day(employee: str, date: str, vacation_type: str = "V", request_type: str = "create", status: str = "accepted", **extra):
    return {"employeeId": employee, "date": date, "vacationType": vacation_type, "requestType": request_type, "requestStatus": status, **extra}


def test_vacation_days_off_accepted_delete_cancels_its_day_only():
    _, mod = module([
        _day("e1", "2026-05-04", timeType="full_day"),
        _day("e1", "2026-05-04", request_type="delete", timeType="full_day"),
        _day("e1", "2026-05-05", timeType="full_day"),
        _day("e2", "2026-05-04", timeType="full_day"),
    ])
    days = mod.vacation_days_off(*MAY)
    assert [(day.employee_id, day.date) for day in days] == [("e2", "2026-05-04"), ("e1", "2026-05-05")]


def test_vacation_days_off_cancelling_one_policy_leaves_another_alone():
    _, mod = module([
        _day("e1", "2026-05-04", "A"),
        _day("e1", "2026-05-04", "A", request_type="delete"),
        _day("e1", "2026-05-04", "B"),
    ])
    assert [day.vacation_type for day in mod.vacation_days_off(*MAY)] == ["B"]


def test_vacation_days_off_by_admin_delete_cancels_too():
    _, mod = module([_day("e1", "2026-05-04"), _day("e1", "2026-05-04", request_type="delete", status="by_admin")])
    assert mod.vacation_days_off(*MAY) == []


def test_vacation_days_off_pending_cancellation_keeps_the_day():
    _, mod = module([_day("e1", "2026-05-04"), _day("e1", "2026-05-04", request_type="delete", status="pending")])
    days = mod.vacation_days_off(*MAY, statuses=["accepted", "pending"])
    assert [(day.employee_id, day.date) for day in days] == [("e1", "2026-05-04")]


def test_vacation_days_off_pending_only_applies_accepted_cancellations_and_drops_accepted_rows():
    _, mod = module([
        _day("e1", "2026-05-04", status="pending"),
        _day("e1", "2026-05-04", request_type="delete"),
        _day("e1", "2026-05-05", status="pending"),
        _day("e1", "2026-05-06"),
        _day("e1", "2026-05-07", request_type="delete", status="pending"),
    ])
    assert [day.date for day in mod.vacation_days_off(*MAY, statuses=["pending"])] == ["2026-05-05"]


def test_vacation_days_off_by_admin_rows_are_returned_only_when_requested():
    _, mod = module([_day("e1", "2026-05-04", status="by_admin")])
    assert mod.vacation_days_off(*MAY) == []
    assert len(mod.vacation_days_off(*MAY, statuses=["accepted", "by_admin"])) == 1


def test_vacation_days_off_collapses_rows_differing_only_by_request_type():
    _, mod = module([
        _day("e1", "2026-05-04", timeType="full_day"),
        _day("e1", "2026-05-04", request_type="edit", timeType="full_day"),
    ])
    days = dump(mod.vacation_days_off(*MAY))
    assert len(days) == 1
    assert "requestType" not in days[0] and "requestStatus" not in days[0]


def test_vacation_days_off_keeps_distinct_policies_and_part_day_slots():
    _, mod = module([
        _day("e1", "2026-05-04", "A", timeType="partial_day", startTime="09:00", endTime="11:00"),
        _day("e1", "2026-05-04", "A", timeType="partial_day", startTime="15:00", endTime="17:00"),
        _day("e1", "2026-05-04", "B", timeType="partial_day", startTime="09:00", endTime="11:00"),
    ])
    days = mod.vacation_days_off(*MAY, include_times=True)
    assert len(days) == 3
    assert (days[0].start_time, days[0].end_time) == ("09:00", "11:00")


def test_vacation_days_off_times_only_with_include_times_and_nulls_missing_values():
    _, mod = module([{"employeeId": "e1", "date": "2026-05-04", "requestType": "create", "requestStatus": "accepted"}])
    assert dump(mod.vacation_days_off(*MAY)) == [
        {"employeeId": "e1", "date": "2026-05-04", "timeType": None, "vacationType": None}
    ]
    assert dump(mod.vacation_days_off(*MAY, include_times=True)) == [
        {"employeeId": "e1", "date": "2026-05-04", "timeType": None, "vacationType": None, "startTime": None, "endTime": None}
    ]


def test_vacation_days_off_sorts_by_date_then_employee():
    _, mod = module([
        {"employeeId": "e2", "date": "2026-05-06", "requestType": "create", "requestStatus": "accepted"},
        {"employeeId": "e2", "date": "2026-05-04", "requestType": "create", "requestStatus": "accepted"},
        {"employeeId": "e1", "date": "2026-05-06", "requestType": "create", "requestStatus": "accepted"},
    ])
    days = mod.vacation_days_off(*MAY)
    assert [f"{day.date}/{day.employee_id}" for day in days] == ["2026-05-04/e2", "2026-05-06/e1", "2026-05-06/e2"]


# ---------------------------------------------------------------------------
# day_off_requests
# ---------------------------------------------------------------------------


def test_day_off_requests_select_list_aggregates_and_group_by():
    bi, mod = module()
    mod.day_off_requests()
    query = bi.last()
    assert query["from"] == "schedule_context_day_off_request"
    assert query["select"] == [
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
    assert query["limit"] == 50_000
    assert query["groupBy"] == [item["field"] for item in query["select"] if "aggregate" not in item]
    assert len(query["groupBy"]) == 15
    assert "schedule_context_day_off.date" not in query["groupBy"]


@pytest.mark.parametrize(
    ("kwargs", "where"),
    [
        ({}, [{"field": "schedule_context_vacation_type.id", "operator": "IS NOT NULL"}]),
        ({"kind": "absence"}, [{"field": "schedule_context_absence_type.id", "operator": "IS NOT NULL"}]),
        ({"kind": "any"}, []),
        ({"kind": "any", "status": "pending"}, [{"field": "schedule_context_day_off_request.status", "operator": "=", "value": "pending"}]),
        (
            {"kind": "any", "from_date": "2026-05-01", "to_date": "2026-05-31"},
            [
                {"field": "schedule_context_day_off_request.created_at", "operator": ">=", "value": "2026-05-01"},
                {"field": "schedule_context_day_off_request.created_at", "operator": "<", "value": "2026-06-01"},
            ],
        ),
        (
            {"kind": "any", "date_field": "resolved_at", "from_date": "2026-05-01", "to_date": "2026-05-01"},
            [
                {"field": "schedule_context_day_off_request.resolved_at", "operator": ">=", "value": "2026-05-01"},
                {"field": "schedule_context_day_off_request.resolved_at", "operator": "<", "value": "2026-05-02"},
            ],
        ),
        (
            {"kind": "any", "employee_ids": ["e1", "e2"], "request_ids": ["r1"]},
            [
                {"field": "core_context_employee.id", "operator": "IN", "value": ["e1", "e2"]},
                {"field": "schedule_context_day_off_request.id", "operator": "IN", "value": ["r1"]},
            ],
        ),
    ],
    ids=["default-vacation", "absence", "any", "status", "created-range", "resolved-range", "ids"],
)
def test_day_off_requests_where(kwargs, where):
    bi, mod = module()
    mod.day_off_requests(**kwargs)
    assert bi.last()["where"] == where


@pytest.mark.parametrize(
    ("to_date", "expected"),
    [("2026-12-31", "2027-01-01"), ("2028-02-28", "2028-02-29"), ("2027-02-28", "2027-03-01"), ("2026-01-31", "2026-02-01")],
)
def test_day_off_requests_to_date_rolls_to_next_day(to_date, expected):
    bi, mod = module()
    mod.day_off_requests(kind="any", to_date=to_date)
    assert bi.last()["where"] == [
        {"field": "schedule_context_day_off_request.created_at", "operator": "<", "value": expected}
    ]


@pytest.mark.parametrize(
    "kwargs",
    [{"to_date": bad} for bad in ["2026-5-1", "2026-02-30", "tomorrow", "2026-13-01", "", "0099-01-01"]]
    + [{"from_date": "2026-02-30"}],
)
def test_day_off_requests_rejects_malformed_dates_before_the_gateway(kwargs):
    bi, mod = module()
    with pytest.raises(SesameError):
        mod.day_off_requests(**kwargs)
    assert bi.calls == 0


def test_day_off_requests_throws_when_truncated():
    _, mod = module({"data": [], "meta": {"currentPage": 1, "perPage": 10, "hasMore": True}})
    with pytest.raises(SesameError, match="more than 10 rows"):
        mod.day_off_requests(limit=10)


def test_day_off_requests_empty_ids_skip_the_gateway():
    bi, mod = module()
    assert mod.day_off_requests(employee_ids=[]) == []
    assert mod.day_off_requests(request_ids=[]) == []
    assert bi.calls == 0


def test_day_off_requests_honours_limit():
    bi, mod = module()
    mod.day_off_requests(limit=10)
    assert bi.last()["limit"] == 10


BASE_REQUEST = {
    "requestId": "r1",
    "employeeId": "e1",
    "status": "accepted",
    "type": "create",
    "comment": "Playa",
    "resolutionComment": "",
    "hasDocument": 0,
    "createdAt": "2026-05-01 10:00:00",
    "updatedAt": "2026-05-02 10:00:00",
    "resolvedAt": "2026-05-02 10:00:00",
    "autoAcceptedByExecutor": True,
    "managerName": "Oscar",
    "vacationType": "Sesame Valencia",
    "absenceType": None,
    "startDate": "2026-06-01",
    "endDate": "2026-06-05",
    "days": "5",
}


def test_day_off_requests_dedupes_by_request_merging_manager_names():
    _, mod = module([
        BASE_REQUEST,
        {**BASE_REQUEST, "managerName": "Cristina"},
        {**BASE_REQUEST, "managerName": "Oscar"},
        {**BASE_REQUEST, "requestId": "r2", "managerName": None},
    ])
    rows = mod.day_off_requests()
    assert len(rows) == 2
    assert rows[0].request_id == "r1"
    assert rows[0].manager_names == ["Oscar", "Cristina"]
    assert (rows[1].request_id, rows[1].manager_names) == ("r2", [])


def test_day_off_requests_projects_and_coerces_a_row():
    _, mod = module([BASE_REQUEST])
    assert dump(mod.day_off_requests()) == [
        {
            "requestId": "r1",
            "employeeId": "e1",
            "status": "accepted",
            "type": "create",
            "comment": "Playa",
            "resolutionComment": None,
            "hasDocument": False,
            "createdAt": "2026-05-01 10:00:00",
            "updatedAt": "2026-05-02 10:00:00",
            "resolvedAt": "2026-05-02 10:00:00",
            "autoAcceptedByExecutor": True,
            "managerNames": ["Oscar"],
            "vacationType": "Sesame Valencia",
            "absenceType": None,
            "absenceTypePrivate": False,
            "startDate": "2026-06-01",
            "endDate": "2026-06-05",
            "days": 5,
        }
    ]


@pytest.mark.parametrize(
    ("caller", "privacy", "expected"),
    [("someone-else", "private", None), ("e1", "private", "Médica"), ("someone-else", "public", "Médica")],
    ids=["masks-others-private", "shows-own-private", "keeps-public"],
)
def test_day_off_requests_private_absence_type_masking(caller, privacy, expected):
    _, mod = module([{**BASE_REQUEST, "vacationType": None, "absenceType": "Médica", "absencePrivacy": privacy}], caller)
    [row] = mod.day_off_requests(kind="absence")
    assert (row.absence_type, row.absence_type_private) == (expected, privacy == "private")


def test_day_off_requests_nulls_the_date_measures_together():
    _, mod = module([{**BASE_REQUEST, "startDate": None, "endDate": None, "days": 0}])
    [row] = mod.day_off_requests()
    assert (row.start_date, row.end_date, row.days) == (None, None, None)


def test_day_off_requests_normalizes_the_v2_envelope():
    _, mod = module({"data": [BASE_REQUEST], "meta": {"currentPage": 1, "perPage": 50000, "hasMore": False}})
    assert len(mod.day_off_requests()) == 1


@pytest.mark.parametrize(("value", "expected"), [(True, True), (1, True), ("1", True), ("true", True), (1.0, True), (0, False), ("yes", False), (None, False), (2, False)])
def test_day_off_requests_flag_truthiness(value, expected):
    _, mod = module([{**BASE_REQUEST, "hasDocument": value}])
    assert mod.day_off_requests()[0].has_document is expected


# ---------------------------------------------------------------------------
# Wire body over the real BiClient
# ---------------------------------------------------------------------------


def test_wire_body_serializes_in_arrays_drops_is_not_null_value_and_unwraps_v2():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={"data": [{**ROW, "vacationType": "V"}], "meta": {"currentPage": 1, "perPage": 50000, "hasMore": False}},
        )

    sdk = make_sdk(handler)
    days = sdk.analytics.vacation_days_off(*MAY, employee_ids=["e1"])
    assert dump(days) == [{**EXPECTED_ROW, "vacationType": "V"}]

    [request] = requests
    assert str(request.url) == "https://gateway.sesametime.com/analytics/report-query"
    body = json.loads(request.content)
    assert body["from"] == "schedule_context_day_off"
    assert body["limit"] == 50_000
    assert {"field": "schedule_context_day_off_request.status", "operator": "IN", "value": ["accepted", "by_admin"]} in body["where"]
    assert {"field": "core_context_employee.id", "operator": "IN", "value": ["e1"]} in body["where"]
    assert {"field": "schedule_context_vacation_type.id", "operator": "IS NOT NULL"} in body["where"]
    assert "schedule_context_vacation_type.name" in body["group_by"]


def test_client_wires_the_session_employee_as_caller():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[{**BASE_REQUEST, "employeeId": "employee-1", "absenceType": "Médica", "absencePrivacy": "private"}])

    [row] = make_sdk(handler).analytics.day_off_requests(kind="absence")
    assert row.absence_type == "Médica"


# ---------------------------------------------------------------------------
# daily_shifts
# ---------------------------------------------------------------------------


def test_daily_shifts_sends_the_exact_query():
    bi, mod = module()
    mod.daily_shifts("2026-05-01", "2026-05-03", employee_ids=["e1"])
    assert bi.last() == {
        "from": "schedule_context_check",
        "select": [
            {"field": "core_context_employee.id", "alias": "employee_id"},
            {"field": "schedule_context_check.date", "alias": "date"},
            {"field": "schedule_context_check.type", "alias": "type"},
            {"field": "schedule_context_work_break.name", "alias": "break_name"},
            {"field": "schedule_context_check.seconds_worked", "alias": "longest_session_seconds", "aggregate": "MAX"},
            {"field": "schedule_context_check.accumulated_seconds", "alias": "total_seconds", "aggregate": "SUM"},
            {"field": "schedule_context_check.accumulated_seconds", "alias": "count", "aggregate": "COUNT"},
            {"field": "schedule_context_check.check_out_check_datetime", "alias": "last_check_out", "aggregate": "MAX"},
            {"field": "schedule_context_check.check_out_check_datetime", "alias": "closed_count", "aggregate": "COUNT"},
        ],
        "where": [
            {"field": "schedule_context_check.date", "operator": ">=", "value": "2026-05-01"},
            {"field": "schedule_context_check.date", "operator": "<=", "value": "2026-05-03"},
            {"field": "core_context_employee.id", "operator": "IN", "value": ["e1"]},
        ],
        "groupBy": [
            "core_context_employee.id",
            "schedule_context_check.date",
            "schedule_context_check.type",
            "schedule_context_work_break.name",
        ],
        "limit": 50_000,
    }


def test_daily_shifts_omits_the_employee_filter_without_ids():
    bi, mod = module()
    mod.daily_shifts("2026-05-01", "2026-05-01")
    assert len(bi.last()["where"]) == 2


def test_daily_shifts_buckets_work_and_pause_rows_coerces_and_sorts():
    _, mod = module([
        {"employee_id": "b", "date": "2026-05-01", "type": "work", "break_name": None, "longest_session_seconds": "100", "total_seconds": "100", "count": "1", "last_check_out": "2026-05-01 10:00:00", "closed_count": "1"},
        {"employee_id": "a", "date": "2026-05-02", "type": "work", "break_name": None, "longest_session_seconds": "50", "total_seconds": "50", "count": "1", "last_check_out": None, "closed_count": "0"},
        {"employee_id": "a", "date": "2026-05-01", "type": "work", "break_name": "", "longest_session_seconds": "3600", "total_seconds": "3600", "count": "2", "last_check_out": "2026-05-01 12:00:00", "closed_count": "1"},
        {"employee_id": "a", "date": "2026-05-01", "type": "WORK", "break_name": "", "longest_session_seconds": 7200, "total_seconds": 7200, "count": 1, "last_check_out": "2026-05-01 18:00:00", "closed_count": 1},
        {"employee_id": "a", "date": "2026-05-01", "type": "pause", "break_name": " Coffee ", "count": "2"},
        {"employee_id": "a", "date": "2026-05-01", "type": "pause", "break_name": "  ", "count": "1"},
    ])
    assert dump(mod.daily_shifts("2026-05-01", "2026-05-02")) == [
        {"employeeId": "a", "date": "2026-05-01", "workSeconds": 10800, "longestSessionSeconds": 7200, "workSegments": 3, "openSessions": 1, "lastCheckOut": "2026-05-01 18:00:00", "breaksTaken": {"Coffee": 2}},
        {"employeeId": "b", "date": "2026-05-01", "workSeconds": 100, "longestSessionSeconds": 100, "workSegments": 1, "openSessions": 0, "lastCheckOut": "2026-05-01 10:00:00", "breaksTaken": {}},
        {"employeeId": "a", "date": "2026-05-02", "workSeconds": 50, "longestSessionSeconds": 50, "workSegments": 1, "openSessions": 1, "lastCheckOut": None, "breaksTaken": {}},
    ]


def test_daily_shifts_accepts_the_v2_envelope():
    _, mod = module({"data": [{"employee_id": "a", "date": "2026-05-01", "type": "work", "count": 1, "total_seconds": 5, "longest_session_seconds": 5, "closed_count": 1}], "meta": {"hasMore": False}})
    assert len(mod.daily_shifts("2026-05-01", "2026-05-01")) == 1


def test_daily_shifts_empty_ids_skip_the_gateway():
    bi, mod = module()
    assert mod.daily_shifts("2026-05-01", "2026-05-02", employee_ids=[]) == []
    assert bi.calls == 0


@pytest.mark.parametrize("dates", [("2026-02-30", "2026-03-01"), ("2026-03-01", "nope")])
def test_daily_shifts_rejects_bad_dates_before_the_gateway(dates):
    bi, mod = module()
    with pytest.raises(SesameError):
        mod.daily_shifts(*dates)
    assert bi.calls == 0


def test_daily_shifts_throws_when_truncated():
    _, mod = module({"data": [], "meta": {"hasMore": True}})
    with pytest.raises(SesameError, match="truncated"):
        mod.daily_shifts("2026-05-01", "2026-05-02", limit=10)


def test_daily_shifts_compares_last_check_out_as_an_instant():
    _, mod = module([
        {"employee_id": "a", "date": "2026-10-27", "type": "work", "break_name": None, "count": 1, "total_seconds": 5, "longest_session_seconds": 5, "last_check_out": "2026-10-27T18:00:00+01:00", "closed_count": 1},
        {"employee_id": "a", "date": "2026-10-27", "type": "work", "break_name": "x", "count": 1, "total_seconds": 5, "longest_session_seconds": 5, "last_check_out": "2026-10-27T17:30:00Z", "closed_count": 1},
    ])
    [day] = mod.daily_shifts("2026-10-27", "2026-10-27")
    # 17:30Z is later than 18:00+01:00 (= 17:00Z), although it sorts lower as a string.
    assert day.last_check_out == "2026-10-27T17:30:00Z"


# ---------------------------------------------------------------------------
# Profile methods
# ---------------------------------------------------------------------------


def profile_query(columns: list[str], extra: list[dict] | None = None) -> dict:
    return {
        "from": "core_context_employee",
        "select": [
            {"field": "core_context_employee.id", "alias": "employee_id"},
            *({"field": f"core_context_employee_profile.{column}", "alias": column} for column in columns),
        ],
        "where": [{"field": "core_context_employee.status", "operator": "=", "value": "active"}, *(extra or [])],
        "limit": 50_000,
    }


def test_employee_profile_completeness_sends_the_exact_query_and_reports_blanks():
    bi, mod = module([
        {"employee_id": "a", "city": " ", "nationality": "ES"},
        {"employee_id": "a", "city": "dup", "nationality": "dup"},
        {"employee_id": "b", "city": "Madrid", "nationality": None},
    ])
    out = mod.employee_profile_completeness(fields=["city", "nationality"], employee_ids=["a", "b"])
    assert bi.last() == profile_query(
        ["city", "nationality"], [{"field": "core_context_employee.id", "operator": "IN", "value": ["a", "b"]}]
    )
    assert dump(out) == [{"employeeId": "a", "missing": ["city"]}, {"employeeId": "b", "missing": ["nationality"]}]


def test_employee_profile_completeness_maps_fields_and_skips_the_gateway_on_empty_input():
    bi, mod = module([])
    mod.employee_profile_completeness(fields=["emergencyPhone", "maritalStatus"])
    assert bi.last() == profile_query(["emergency_phone", "marital_status"])
    calls = bi.calls
    assert mod.employee_profile_completeness(employee_ids=[]) == []
    assert mod.employee_profile_completeness(fields=[]) == []
    assert bi.calls == calls


def test_employee_profile_completeness_defaults_to_every_field():
    bi, mod = module([{"employee_id": "a"}])
    out = mod.employee_profile_completeness()
    columns = ["emergency_phone", "personal_email", "address", "city", "province", "country", "nationality", "marital_status"]
    assert bi.last() == profile_query(columns)
    assert out[0].missing == ["emergencyPhone", "personalEmail", "address", "city", "province", "country", "nationality", "maritalStatus"]


def test_profile_methods_reject_zip_and_unknown_fields_before_the_gateway():
    bi, mod = module([])
    with pytest.raises(SesameError):
        mod.employee_profile_completeness(fields=["zip"])  # type: ignore[list-item]
    with pytest.raises(SesameError):
        mod.profile_distribution("zip")  # type: ignore[arg-type]
    with pytest.raises(SesameError):
        mod.employee_profile_completeness(fields=["professionalCategory"])  # type: ignore[list-item]
    assert bi.calls == 0


@pytest.mark.parametrize("field", ["personalEmail", "address", "emergencyPhone", "professionalCategory"])
def test_profile_distribution_rejects_free_text_fields(field):
    bi, mod = module([])
    with pytest.raises(SesameError, match="Unsupported distribution field"):
        mod.profile_distribution(field)  # type: ignore[arg-type]
    assert bi.calls == 0


def test_profile_distribution_parses_nationality_json_lists():
    _, mod = module([
        {"employee_id": "1", "nationality": '["ES"]'},
        {"employee_id": "2", "nationality": '["ES","IT"],["ES"]'},
        {"employee_id": "3", "nationality": None},
    ])
    assert dump(mod.profile_distribution("nationality")) == [
        {"value": "ES", "count": 2},
        {"value": "(sin informar)", "count": 1},
        {"value": "IT", "count": 1},
    ]


def test_profile_distribution_folds_variants_and_buckets_blanks():
    bi, mod = module({
        "data": [
            {"employee_id": "1", "nationality": "Española"},
            {"employee_id": "2", "nationality": "española "},
            {"employee_id": "3", "nationality": "Española"},
            {"employee_id": "4", "nationality": "Francesa"},
            {"employee_id": "5", "nationality": "  "},
            {"employee_id": "6", "nationality": None},
        ],
        "meta": {"hasMore": False},
    })
    out = mod.profile_distribution("nationality")
    assert bi.last() == profile_query(["nationality"])
    assert dump(out) == [
        {"value": "Española", "count": 3},
        {"value": "(sin informar)", "count": 2},
        {"value": "Francesa", "count": 1},
    ]


def test_profile_distribution_on_a_plain_field():
    bi, mod = module([
        {"employee_id": "1", "marital_status": "single"},
        {"employee_id": "2", "marital_status": "SINGLE"},
        {"employee_id": "3", "marital_status": "single"},
        {"employee_id": "4", "marital_status": "married"},
    ])
    assert dump(mod.profile_distribution("maritalStatus", employee_ids=["1"])) == [
        {"value": "single", "count": 3},
        {"value": "married", "count": 1},
    ]
    assert bi.last()["select"][1] == {"field": "core_context_employee_profile.marital_status", "alias": "marital_status"}
    assert mod.profile_distribution("city", employee_ids=[]) == []


def test_profile_reads_throw_when_truncated():
    _, mod = module({"data": [], "meta": {"hasMore": True}})
    with pytest.raises(SesameError, match="truncated"):
        mod.profile_distribution("city", limit=5)


def test_workforce_demographics_query_name_filters_and_aggregates():
    bi, mod = module([
        {"employee_id": "a", "birthday": "2000-06-15", "nationality": "ES", "department": "Ventas", "office": "HQ,HQ"},
        {"employee_id": "a", "birthday": "1990-01-01", "nationality": "FR", "department": "Ventas", "office": "HQ"},
        {"employee_id": "b", "birthday": "1980-01-01", "nationality": "es", "department": "VENTÁS norte", "office": "hq"},
        {"employee_id": "c", "birthday": None, "nationality": None, "department": "Ventas", "office": "HQ"},
        {"employee_id": "x", "birthday": "1970-01-01", "nationality": "ES", "department": "IT", "office": "HQ"},
        {"employee_id": "y", "birthday": "1970-01-01", "nationality": "ES", "department": "Ventas", "office": "Remote"},
    ])
    out = mod.workforce_demographics(department_name="ventas", office_name="HQ", reference_date="2026-06-14", min_group_size=2)
    assert bi.last() == {
        "from": "core_context_employee",
        "select": [
            {"field": "core_context_employee.id", "alias": "employee_id"},
            {"field": "core_context_employee.birthday", "alias": "birthday"},
            {"field": "core_context_employee_profile.nationality", "alias": "nationality"},
            {"field": "core_context_department.name", "alias": "department"},
            {"field": "core_context_office.name", "alias": "office"},
        ],
        "where": [{"field": "core_context_employee.status", "operator": "=", "value": "active"}],
        "limit": 50_000,
    }
    # a: 2000-06-15 at 2026-06-14 is 25 (birthday not reached), b: 46. x and y are filtered out.
    assert dump(out) == {
        "headcount": 3,
        "withBirthday": 2,
        "ageStatsWithheld": False,
        "averageAge": 35.5,
        "medianAge": 35.5,
        "ageBuckets": [
            {"label": "<25", "count": 0},
            {"label": "25-34", "count": 1},
            {"label": "35-44", "count": 0},
            {"label": "45-54", "count": 1},
            {"label": "55+", "count": 0},
        ],
        "nationalities": [{"value": "ES", "count": 2}, {"value": "(sin informar)", "count": 1}],
    }


def test_workforce_demographics_withholds_small_groups_by_default():
    _, mod = module([
        {"employee_id": "a", "birthday": "1990-01-01", "nationality": '["ES"]'},
        {"employee_id": "b", "birthday": "1980-01-01", "nationality": '["ES"]'},
        {"employee_id": "c", "birthday": None, "nationality": '["ES"],["ES","PT"]'},
        {"employee_id": "d", "birthday": None, "nationality": '["FR"]'},
    ])
    assert dump(mod.workforce_demographics(reference_date="2026-06-14")) == {
        "headcount": 4,
        "withBirthday": 2,
        "ageStatsWithheld": True,
        "averageAge": None,
        "medianAge": None,
        "ageBuckets": [],
        "nationalities": [{"value": "ES", "count": 3}, {"value": "(others)", "count": 2}],
    }


def test_workforce_demographics_rounds_half_up_like_math_round():
    # Ages 20, 20, 20, 21 → mean 20.25: Math.round(202.5) is 203, Python's round() would give 202.
    # A birthday with a time part counts through its YYYY-MM-DD prefix.
    _, mod = module([
        {"employee_id": "a", "birthday": "2006-01-01"},
        {"employee_id": "b", "birthday": "2006-03-01"},
        {"employee_id": "c", "birthday": "2006-01-01T00:00:00"},
        {"employee_id": "d", "birthday": "2005-01-01"},
    ])
    out = mod.workforce_demographics(reference_date="2026-06-14", min_group_size=1)
    assert (out.average_age, out.median_age, out.with_birthday) == (20.3, 20, 4)


def test_workforce_demographics_defaults_reference_date_to_today_utc():
    time_machine = pytest.importorskip("time_machine")
    from datetime import datetime, timezone

    _, mod = module([{"employee_id": "a", "birthday": "2000-06-15"} for _ in range(1)])
    with time_machine.travel(datetime(2026, 6, 14, 23, 30, tzinfo=timezone.utc), tick=False):
        assert mod.workforce_demographics(min_group_size=1).median_age == 25
    with time_machine.travel(datetime(2026, 6, 15, 0, 30, tzinfo=timezone.utc), tick=False):
        assert mod.workforce_demographics(min_group_size=1).median_age == 26


@pytest.mark.parametrize("kwargs", [{"reference_date": "x"}, {"min_group_size": 0}, {"min_group_size": 1.5}, {"min_group_size": True}])
def test_workforce_demographics_rejects_bad_reference_date_or_min_group_size(kwargs):
    bi, mod = module([])
    with pytest.raises(SesameError):
        mod.workforce_demographics(**kwargs)
    assert bi.calls == 0


# ---------------------------------------------------------------------------
# core / schedule-dimension helpers
# ---------------------------------------------------------------------------

ACTIVE = {"field": "core_context_employee.status", "operator": "=", "value": "active"}


def test_employees_by_role_sends_count_distinct_grouped_by_role():
    bi, mod = module([{"name": "Admin", "count": "2"}, {"name": "", "count": 1}])
    rows = mod.employees_by_role()
    assert bi.last() == {
        "from": "core_context_employee",
        "select": [
            {"field": "core_context_role.name", "alias": "name"},
            {"field": "core_context_employee.id", "alias": "count", "aggregate": "COUNT_DISTINCT"},
        ],
        "where": [ACTIVE],
        "groupBy": ["core_context_role.name"],
        "limit": 50_000,
    }
    assert dump(rows) == [{"role": "Admin", "count": 2}, {"role": None, "count": 1}]


def test_employees_by_group_uses_group_name_and_filter_and_short_circuits():
    bi, mod = module([{"name": "G", "count": 3}])
    assert dump(mod.employees_by_group(employee_ids=["e1"])) == [{"group": "G", "count": 3}]
    assert bi.last()["select"][0]["field"] == "core_context_group.name"
    assert {"field": "core_context_employee.id", "operator": "IN", "value": ["e1"]} in bi.last()["where"]
    assert mod.employees_by_group(employee_ids=[]) == []
    assert bi.calls == 1


def test_entity_groups_returns_distinct_non_blank_names():
    bi, mod = module([{"name": "A"}, {"name": "A"}, {"name": " "}, {"name": "B"}])
    assert mod.entity_groups() == ["A", "B"]
    assert bi.last()["select"] == [{"field": "core_context_entity_group.name", "alias": "name"}]
    assert bi.last()["groupBy"] == ["core_context_entity_group.name"]


def test_company_info_selects_six_columns_with_a_fixed_limit():
    bi, mod = module([
        {"name": "Acme", "vat": "B1", "address": "", "city": "BCN", "zip": "08001", "phone": None},
        {"name": "Beta", "vat": "B2", "address": "x", "city": "MAD", "zip": "28001", "phone": "1"},
    ])
    assert dump(mod.company_info()) == [
        {"name": "Acme", "vat": "B1", "address": None, "city": "BCN", "zip": "08001", "phone": None},
        {"name": "Beta", "vat": "B2", "address": "x", "city": "MAD", "zip": "28001", "phone": "1"},
    ]
    assert bi.last()["from"] == "core_context_employee"
    assert bi.last()["limit"] == 50
    assert [item["field"] for item in bi.last()["select"]] == [
        f"core_context_company.{column}" for column in ["name", "vat", "address", "city", "zip", "phone"]
    ]
    bi.result = []
    assert mod.company_info() == []


def test_checks_by_device_sends_the_exact_query():
    bi, mod = module([{"device": "Kiosk", "office": "", "count": "4"}])
    rows = mod.checks_by_device("2026-10-01", "2026-10-31", employee_ids=["e1"])
    assert bi.last() == {
        "from": "schedule_context_check",
        "select": [
            {"field": "schedule_context_check_in_device.name", "alias": "device"},
            {"field": "schedule_context_check_in_office.name", "alias": "office"},
            {"field": "schedule_context_check.check_in_check_datetime", "alias": "count", "aggregate": "COUNT"},
        ],
        "where": [
            {"field": "schedule_context_check.date", "operator": ">=", "value": "2026-10-01"},
            {"field": "schedule_context_check.date", "operator": "<=", "value": "2026-10-31"},
            {"field": "schedule_context_check.type", "operator": "=", "value": "work"},
            {"field": "core_context_employee.id", "operator": "IN", "value": ["e1"]},
        ],
        "groupBy": ["schedule_context_check_in_device.name", "schedule_context_check_in_office.name"],
        "limit": 50_000,
    }
    assert dump(rows) == [{"device": "Kiosk", "office": None, "count": 4}]


def test_checks_by_office_honours_direction_and_work_check_type_maps_rows():
    bi, mod = module([{"office": "HQ", "count": 3}])
    assert dump(mod.checks_by_office("2026-10-01", "2026-10-02", direction="out")) == [{"office": "HQ", "count": 3}]
    assert bi.last()["select"][0]["field"] == "schedule_context_check_out_office.name"
    mod.checks_by_office("2026-10-01", "2026-10-02")
    assert bi.last()["select"][0]["field"] == "schedule_context_check_in_office.name"
    bi.result = [{"workCheckType": "remote", "count": 2}]
    assert dump(mod.checks_by_work_check_type("2026-10-01", "2026-10-02")) == [{"workCheckType": "remote", "count": 2}]
    assert bi.last()["select"][0]["field"] == "schedule_context_work_check_type.name"


def test_check_helpers_honour_check_type():
    bi, mod = module([])
    mod.checks_by_work_check_type("2026-10-01", "2026-10-02", check_type="pause")
    assert {"field": "schedule_context_check.type", "operator": "=", "value": "pause"} in bi.last()["where"]
    mod.checks_by_office("2026-10-01", "2026-10-02", check_type="all")
    assert not any(item["field"] == "schedule_context_check.type" for item in bi.last()["where"])


def test_check_helpers_short_circuit_on_empty_ids_and_reject_bad_dates():
    bi, mod = module()
    assert mod.checks_by_device("2026-10-01", "2026-10-02", employee_ids=[]) == []
    with pytest.raises(SesameError):
        mod.checks_by_office("nope", "2026-10-02")
    assert bi.calls == 0


def test_schedule_templates_sends_the_exact_query():
    bi, mod = module([{"name": "T", "scheduleRange": "weekly", "weekday": "mon", "startTime": "09:00:00", "endTime": ""}])
    assert dump(mod.schedule_templates()) == [
        {"name": "T", "scheduleRange": "weekly", "weekday": "mon", "startTime": "09:00:00", "endTime": None}
    ]
    query = bi.last()
    assert query["from"] == "schedule_context_schedule_template"
    assert query["where"] == []
    assert len(query["groupBy"]) == 5


# ---------------------------------------------------------------------------
# JavaScript-semantics helpers
# ---------------------------------------------------------------------------


def test_number_coercion_follows_js_number():
    from sesamehr.modules.analytics import _to_number

    assert _to_number("5") == 5 and isinstance(_to_number("5"), int)
    assert _to_number(" 2.5 ") == 2.5
    assert _to_number("") == 0
    assert _to_number(None) == 0
    assert _to_number(True) == 1
    assert _to_number("0x1A") == 26
    assert _to_number(["7"]) == 7
    for bad in ["abc", "1_000", "5px", {}, [1, 2]]:
        assert _to_number(bad) != _to_number(bad)  # NaN


def test_null_if_blank_uses_js_string():
    from sesamehr.modules.analytics import _null_if_blank

    assert _null_if_blank(True) == "true"
    assert _null_if_blank(5.0) == "5"
    assert _null_if_blank("\ufeff ") is None
    assert _null_if_blank(" x ") == " x "
    assert _null_if_blank(None) is None
