import json
from datetime import date

import httpx

from conftest import Recorder, make_sdk


def bi_recorder() -> Recorder:
    return Recorder(lambda request: httpx.Response(200, json=[]))


def bi_body(recorder: Recorder) -> dict:
    return json.loads(recorder.last.content)


# --- BI reads ---


def test_calendars_queries_vacation_calendars():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.vacations.calendars()

    body = bi_body(recorder)
    assert body["from"] == "schedule_context_calendar"
    assert {
        "field": "schedule_context_calendar.calendar_type_type",
        "operator": "=",
        "value": "vacation",
    } in body["where"]
    assert body["limit"] == 500


def test_calendars_filters_by_year():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.vacations.calendars(year=2026)

    assert {"field": "schedule_context_calendar.year", "operator": "=", "value": "2026"} in bi_body(recorder)["where"]


def test_balance_by_employee_defaults_to_current_year():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.vacations.balance_by_employee()

    assert {
        "field": "schedule_context_calendar.year",
        "operator": "=",
        "value": str(date.today().year),
    } in bi_body(recorder)["where"]


def test_history_filters_by_date_range():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.vacations.history("2026-01-01", "2026-12-31")

    body = bi_body(recorder)
    assert body["from"] == "schedule_context_day_off"
    assert {"field": "schedule_context_day_off.date", "operator": ">=", "value": "2026-01-01"} in body["where"]


def test_by_type_groups_by_absence_type():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.vacations.by_type("2026-01-01", "2026-12-31")

    assert "schedule_context_absence_type.name" in bi_body(recorder)["group_by"]


def test_pending_requests_filters_by_pending_status():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.vacations.pending_requests()

    body = bi_body(recorder)
    assert body["from"] == "schedule_context_day_off_request"
    assert {"field": "schedule_context_day_off_request.status", "operator": "=", "value": "pending"} in body["where"]


def test_requests_by_employee_groups_by_employee():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.vacations.requests_by_employee()

    assert "core_context_employee.name" in bi_body(recorder)["group_by"]


# --- REST writes ---


def test_request_posts_vacation_request_with_dates():
    recorder = Recorder({"data": {"id": "req-1"}})
    sdk = make_sdk(recorder)

    result = sdk.vacations.request(calendar_id="cal-1", dates=["2026-04-01", "2026-04-02"], comment="Spring break")

    assert result == {"id": "req-1"}
    assert recorder.last.url.path == "/api/v3/day-off-requests"
    assert json.loads(recorder.last.content) == {
        "employeeId": "employee-1",
        "calendarId": "cal-1",
        "dates": ["2026-04-01", "2026-04-02"],
        "comment": "Spring break",
    }


def test_request_without_comment_omits_it():
    recorder = Recorder({"data": {"id": "vac-1"}})
    sdk = make_sdk(recorder)

    sdk.vacations.request(calendar_id="cal-1", dates=["2026-07-01", "2026-07-02"])

    assert json.loads(recorder.last.content) == {
        "employeeId": "employee-1",
        "calendarId": "cal-1",
        "dates": ["2026-07-01", "2026-07-02"],
    }


def test_cancel_deletes_the_request():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    sdk.vacations.cancel("req-1")

    assert recorder.last.method == "DELETE"
    assert recorder.last.url.path == "/api/v3/day-off-requests/req-1"
