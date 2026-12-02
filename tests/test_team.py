import json

import httpx

from conftest import Recorder, make_sdk


def bi_recorder(rows=None) -> Recorder:
    return Recorder(lambda request: httpx.Response(200, json=rows if rows is not None else []))


def bi_body(recorder: Recorder) -> dict:
    return json.loads(recorder.last.content)


# --- BI reads ---


def test_status_filters_active_employees():
    recorder = bi_recorder([{"name": "Ana", "email": "ana@x.com", "workStatus": "online"}])
    sdk = make_sdk(recorder)

    members = sdk.team.status()

    body = bi_body(recorder)
    assert body["from"] == "core_context_employee"
    assert {"field": "core_context_employee.status", "operator": "=", "value": "active"} in body["where"]
    assert body["order_by"] == [{"field": "name", "direction": "ASC"}]
    assert body["limit"] == 250
    assert members[0].work_status == "online"


def test_working_filters_online_and_remote():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.team.working()

    assert {
        "field": "core_context_employee.work_status",
        "operator": "IN",
        "value": ["online", "remote"],
    } in bi_body(recorder)["where"]


def test_status_summary_groups_by_work_status():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.team.status_summary()

    assert "core_context_employee.work_status" in bi_body(recorder)["group_by"]


def test_employee_checks_filters_by_name_and_date_range():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.team.employee_checks("antonio", "2026-03-01", "2026-03-31")

    body = bi_body(recorder)
    assert body["from"] == "schedule_context_check"
    assert {"field": "core_context_employee.name", "operator": "LIKE", "value": "%antonio%"} in body["where"]
    assert {"field": "schedule_context_check.date", "operator": ">=", "value": "2026-03-01"} in body["where"]
    assert {"field": "schedule_context_check.date", "operator": "<=", "value": "2026-03-31"} in body["where"]


def test_check_requests_queries_check_request_table():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.team.check_requests()

    body = bi_body(recorder)
    assert body["from"] == "schedule_context_check_request"
    assert {"field": "schedule_context_check_request.status", "operator": "=", "value": "pending"} in body["where"]
    assert body["limit"] == 50


def test_vacation_requests_queries_day_off_request_table():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.team.vacation_requests()

    assert bi_body(recorder)["from"] == "schedule_context_day_off_request"


# --- REST writes ---


def test_create_check_posts_to_checks():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    sdk.team.create_check("emp-2", check_in="2026-03-25T08:00:00")

    assert recorder.last.method == "POST"
    assert recorder.last.url.path == "/api/v3/checks"
    assert json.loads(recorder.last.content) == {
        "employeeId": "emp-2",
        "checkType": "work",
        "checkIn": "2026-03-25T08:00:00",
    }


def test_edit_check_puts_to_check_id():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    sdk.team.edit_check("check-1", check_out="2026-03-25T17:00:00")

    assert recorder.last.method == "PUT"
    assert recorder.last.url.path == "/api/v3/checks/check-1"
    assert json.loads(recorder.last.content) == {"checkType": "work", "checkOut": "2026-03-25T17:00:00"}


def test_delete_check_deletes_check_id():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    sdk.team.delete_check("check-1")

    assert recorder.last.method == "DELETE"
    assert recorder.last.url.path == "/api/v3/checks/check-1"
    assert recorder.last.content == b""


def test_approvals_post_to_id_paths_without_body():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    calls = [
        (sdk.team.approve_check_request, "req-1", "/api/v3/accepted-check-requests/req-1"),
        (sdk.team.reject_check_request, "req-1", "/api/v3/rejected-check-requests/req-1"),
        (sdk.team.approve_vacation, "req-2", "/api/v3/accepted-day-off-requests/req-2"),
        (sdk.team.reject_vacation, "req-2", "/api/v3/rejected-day-off-requests/req-2"),
    ]
    for method, request_id, path in calls:
        method(request_id)
        assert recorder.last.method == "POST"
        assert recorder.last.url.path == path
        assert recorder.last.content == b""
        assert "content-type" not in recorder.last.headers
