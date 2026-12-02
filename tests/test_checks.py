import json
import math
from datetime import datetime, timezone

import httpx
import pytest

from conftest import Recorder, make_sdk


def bi_recorder() -> Recorder:
    return Recorder(lambda request: httpx.Response(200, json=[]))


def bi_body(recorder: Recorder) -> dict:
    return json.loads(recorder.last.content)


# --- REST reads ---


def test_types_lists_check_types_from_public_schedule_api():
    recorder = Recorder({"data": [{"id": "ct-1", "name": "Oficina", "companyId": "company-1", "color": "#fff"}]})
    sdk = make_sdk(recorder)

    types = sdk.checks.types()

    assert recorder.last.method == "GET"
    assert recorder.last.url.path == "/public/schedule/v1/check-types"
    assert recorder.last.url.query == b""
    assert types[0].id == "ct-1"
    assert types[0].company_id == "company-1"
    assert types[0].model_extra == {"color": "#fff"}


def test_types_forwards_query_params():
    recorder = Recorder({"data": []})
    sdk = make_sdk(recorder)

    sdk.checks.types(params={"page": 2})

    assert recorder.last.url.params["page"] == "2"


# --- BI reads ---


def test_history_filters_by_date_range():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.checks.history("2026-03-01", "2026-03-31")

    body = bi_body(recorder)
    assert body["from"] == "schedule_context_check"
    assert {"field": "schedule_context_check.date", "operator": ">=", "value": "2026-03-01"} in body["where"]
    assert {"field": "schedule_context_check.date", "operator": "<=", "value": "2026-03-31"} in body["where"]
    assert body["order_by"] == [{"field": "date", "direction": "DESC"}]
    assert body["limit"] == 250
    assert body["offset"] == 0


@pytest.mark.parametrize(
    ("method", "operation"),
    [("today", "TODAY"), ("this_week", "THIS_WEEK"), ("this_month", "THIS_MONTH")],
)
def test_temporal_reads_use_the_temporal_operation(method, operation):
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    getattr(sdk.checks, method)()

    assert {
        "field": "schedule_context_check.check_in_check_datetime",
        "operation": operation,
    } in bi_body(recorder)["where"]


def test_remote_only_filters_by_is_remote():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.checks.remote_only("2026-03-01", "2026-03-31")

    assert {"field": "schedule_context_check.is_remote", "operator": "=", "value": "1"} in bi_body(recorder)["where"]


def test_open_checks_filters_by_opened():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.checks.open_checks()

    assert {"field": "schedule_context_check.opened", "operator": "=", "value": "1"} in bi_body(recorder)["where"]


def test_hours_by_employee_aggregates_by_employee_name():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.checks.hours_by_employee("2026-03-01", "2026-03-31")

    body = bi_body(recorder)
    assert "core_context_employee.name" in body["group_by"]
    assert any(item["aggregate"] == "SUM" and item["alias"] == "totalSeconds" for item in body["select"])


def test_hours_by_department_aggregates_by_department():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.checks.hours_by_department("2026-03-01", "2026-03-31")

    assert "core_context_department.name" in bi_body(recorder)["group_by"]


def test_total_hours_returns_sum_without_group_by():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.checks.total_hours("2026-03-01", "2026-03-31")

    body = bi_body(recorder)
    assert body["group_by"] == []
    assert any(item["aggregate"] == "SUM" and item["alias"] == "totalSeconds" for item in body["select"])


def test_history_passes_employee_filter():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.checks.history("2026-03-01", "2026-03-31", employee="antonio")

    assert {"field": "core_context_employee.name", "operator": "LIKE", "value": "%antonio%"} in bi_body(recorder)["where"]


def test_my_requests_queries_check_request_table():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.checks.my_requests()

    body = bi_body(recorder)
    assert body["from"] == "schedule_context_check_request"
    assert {"field": "schedule_context_check_request.status", "operator": "=", "value": "pending"} in body["where"]


# --- REST writes ---


CHECK_RESULT = {
    "id": "check-1",
    "employeeId": "employee-1",
    "checkType": "work",
    "checkTypeCollectionId": None,
    "checkIn": {
        "online": True,
        "canEdit": False,
        "coordinates": {"latitude": 39.47, "longitude": -0.37},
        "date": "2026-07-15T08:00:00+02:00",
        "deviceId": None,
        "origin": "web",
        "timezone": "Europe/Madrid",
    },
    "checkOut": None,
    "accumulatedSeconds": 0,
    "date": "2026-07-15",
    "isRemote": False,
    "canEditCheckInORCheckOut": True,
    "incidences": [],
    "workStatus": "online",
}


def test_clock_in_posts_with_default_coordinates_and_parses_the_check():
    recorder = Recorder({"data": CHECK_RESULT})
    sdk = make_sdk(recorder)

    result = sdk.checks.clock_in()

    request = recorder.last
    assert request.url.path == "/api/v3/employees/employee-1/check-in"
    assert json.loads(request.content) == {
        "origin": "web",
        "coordinates": {"latitude": 0.0001, "longitude": 0.0001},
    }
    assert result.id == "check-1"
    assert result.employee_id == "employee-1"
    assert result.check_in.coordinates.latitude == 39.47
    assert result.check_in.origin == "web"
    assert result.check_out is None
    assert result.can_edit_check_in_or_check_out is True
    assert result.model_dump(by_alias=True, exclude_unset=True) == CHECK_RESULT


def test_clock_in_uses_provided_coordinates():
    recorder = Recorder({"data": {"id": "check-1"}})
    sdk = make_sdk(recorder)

    sdk.checks.clock_in({"latitude": 39.47, "longitude": -0.37})

    assert json.loads(recorder.last.content)["coordinates"] == {"latitude": 39.47, "longitude": -0.37}


def test_clock_out_posts_to_check_out_endpoint():
    recorder = Recorder({"data": {"id": "check-2"}})
    sdk = make_sdk(recorder)

    sdk.checks.clock_out({"latitude": 39.47, "longitude": -0.38})

    assert recorder.last.url.path == "/api/v3/employees/employee-1/check-out"
    body = json.loads(recorder.last.content)
    assert body == {"origin": "web", "coordinates": {"latitude": 39.47, "longitude": -0.38}}


def test_pause_sends_work_break_id():
    recorder = Recorder({"data": {"id": "check-3"}})
    sdk = make_sdk(recorder)

    sdk.checks.pause("break-123")

    assert recorder.last.url.path == "/api/v3/employees/employee-1/pause"
    assert json.loads(recorder.last.content) == {
        "origin": "web",
        "workBreakId": "break-123",
        "coordinates": {"latitude": 0.0001, "longitude": 0.0001},
    }


def test_breaks_fetches_work_breaks():
    recorder = Recorder(
        {"data": [{"id": "wb-1", "name": "Lunch", "breakMinutes": 60, "remunerated": False, "active": True}]}
    )
    sdk = make_sdk(recorder)

    breaks = sdk.checks.breaks()

    assert recorder.last.url.path == "/api/v3/employees/employee-1/work-breaks"
    assert breaks[0].id == "wb-1"
    assert breaks[0].break_minutes == 60


def test_request_create_posts_with_employee_id_and_structured_timestamp():
    recorder = Recorder({"data": {"id": "req-1"}})
    sdk = make_sdk(recorder)

    result = sdk.checks.request_create(check_in="2026-06-10 09:00", comment="forgot to clock in")

    body = json.loads(recorder.last.content)
    assert recorder.last.url.path == "/api/v3/check-request-for-create"
    assert body["employeeId"] == "employee-1"
    assert body["type"] == "work"
    assert body["comment"] == "forgot to clock in"
    # check_out=None is dropped like `undefined` in the TS SDK
    assert "checkOut" not in body
    assert "workBreakId" not in body

    expected_epoch = int(datetime.fromisoformat("2026-06-10T09:00").timestamp())
    assert body["checkIn"] == {"date": expected_epoch, "origin": "request", "timezone": "Europe/Madrid"}
    assert result == {"id": "req-1"}


def test_request_create_supports_pause_with_work_break_id():
    recorder = Recorder({"data": {"id": "req-2"}})
    sdk = make_sdk(recorder)

    sdk.checks.request_create(
        check_in="2026-03-25T13:00:00+01:00",
        check_out="2026-03-25T14:00:00+01:00",
        type="pause",
        work_break_id="break-xyz",
    )

    body = json.loads(recorder.last.content)
    assert body["type"] == "pause"
    assert body["workBreakId"] == "break-xyz"
    assert body["checkIn"] == {"date": 1774440000, "origin": "request", "timezone": "Europe/Madrid"}
    assert body["checkOut"] == {"date": 1774443600, "origin": "request", "timezone": "Europe/Madrid"}


def test_request_create_explicit_none_type_falls_back_to_work():
    recorder = Recorder({"data": {"id": "req-3"}})
    sdk = make_sdk(recorder)

    sdk.checks.request_create(check_in="2026-03-25T13:00:00Z", type=None)

    assert json.loads(recorder.last.content)["type"] == "work"


def test_request_edit_posts_with_check_id():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    sdk.checks.request_edit("check-1", check_in="2026-03-25T08:00:00Z")

    assert recorder.last.url.path == "/api/v3/check-request-for-update"
    assert json.loads(recorder.last.content) == {
        "employeeId": "employee-1",
        "checkId": "check-1",
        "checkType": "work",
        "checkIn": {"date": 1774425600, "origin": "request", "timezone": "Europe/Madrid"},
    }


def test_request_edit_forwards_pause_type_and_work_break_id():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    sdk.checks.request_edit("check-1", check_in="2026-03-25T13:00:00Z", type="pause", work_break_id="break-xyz")

    body = json.loads(recorder.last.content)
    assert body["checkType"] == "pause"
    assert body["workBreakId"] == "break-xyz"


def test_request_delete_posts_with_check_id():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    sdk.checks.request_delete("check-1", "wrong entry")

    assert recorder.last.url.path == "/api/v3/check-request-for-delete"
    assert json.loads(recorder.last.content) == {
        "employeeId": "employee-1",
        "checkId": "check-1",
        "checkType": "work",
        "comment": "wrong entry",
    }


# --- Timestamp parsing (mirrors the TS `new Date(...)` parse) ---


def test_check_timestamp_date_only_is_utc_midnight():
    from sesamehr.modules.checks import _build_check_timestamp

    expected = int(datetime(2026, 4, 16, tzinfo=timezone.utc).timestamp())
    assert _build_check_timestamp("2026-04-16")["date"] == expected


def test_check_timestamp_floors_fractional_seconds():
    from sesamehr.modules.checks import _build_check_timestamp

    assert _build_check_timestamp("1969-12-31T23:59:59.500Z")["date"] == math.floor(-0.5)

