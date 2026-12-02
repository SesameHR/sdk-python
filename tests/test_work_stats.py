import json

from conftest import Recorder, make_sdk


def test_summary_posts_with_employee_id_and_date_range():
    recorder = Recorder(
        {
            "data": {
                "secondsWorked": 28800,
                "secondsToWork": 28800,
                "balance": 0,
                "workedDays": 1,
                "checksOrigin": {"mobile": 1, "web": 2},
                "checksGeo": {"with": 1, "without": 2},
            }
        }
    )
    sdk = make_sdk(recorder)

    stats = sdk.work_stats.summary("2026-06-01", "2026-06-12")

    assert recorder.last.url.path == "/api/v3/employees-statistics"
    assert json.loads(recorder.last.content) == {
        "employeeIds": ["employee-1"],
        "from": "2026-06-01",
        "to": "2026-06-12",
    }
    assert stats.seconds_worked == 28800
    assert stats.checks_origin.web == 2
    assert stats.checks_geo.with_ == 1


def test_summary_uses_custom_employee_id():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    sdk.work_stats.summary("2026-03-01", "2026-03-31", employee_id="emp-other")

    assert json.loads(recorder.last.content)["employeeIds"] == ["emp-other"]


def test_worked_hours_hits_the_public_report_with_employee_ids_filter():
    recorder = Recorder({"data": [{"employeeId": "e1", "secondsWorked": 3600, "secondsBalance": -60}]})
    sdk = make_sdk(recorder)

    rows = sdk.work_stats.worked_hours("2026-01-01", "2026-01-31", employee_ids=["e1", "e2"])

    assert recorder.last.method == "GET"
    assert recorder.last.url.path == "/public/schedule/v1/reports/worked-hours"
    assert recorder.last.url.params.multi_items() == [
        ("from", "2026-01-01"),
        ("to", "2026-01-31"),
        ("employeeIds[]", "e1"),
        ("employeeIds[]", "e2"),
    ]
    assert rows[0].employee_id == "e1"
    assert rows[0].seconds_balance == -60


def test_worked_hours_sends_optional_flags():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.work_stats.worked_hours("2026-01-01", "2026-01-31", with_checks=True, page=2, items_per_page=50)

    params = recorder.last.url.params
    assert params["withChecks"] == "true"
    assert params["page"] == "2"
    assert params["itemsPerPage"] == "50"
    assert "employeeIds[]" not in params
