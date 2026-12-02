import json

from conftest import Recorder, make_sdk
from sesamehr import BI_TABLES, BI_TEMPORAL, BiQuery


def test_constants_mirror_the_ts_tables_and_temporal_operations():
    assert BI_TABLES == {
        "employees": "core_context_employee",
        "checks": "schedule_context_check",
        "check_requests": "schedule_context_check_request",
        "day_off_requests": "schedule_context_day_off_request",
        "days_off": "schedule_context_day_off",
        "contracts": "contract_context_contract",
        "hour_stats": "schedule_context_computed_hour_stat",
        "calendars": "schedule_context_calendar",
    }
    assert BI_TEMPORAL == {
        "today": "TODAY",
        "yesterday": "YESTERDAY",
        "this_week": "THIS_WEEK",
        "this_month": "THIS_MONTH",
        "last_month": "LAST_MONTH",
        "this_year": "THIS_YEAR",
        "last_year": "LAST_YEAR",
        "last_7_days": "LAST_7_DAYS",
        "last_30_days": "LAST_30_DAYS",
    }


def test_query_forwards_to_the_bi_client_and_unwraps_rows():
    recorder = Recorder({"data": [{"core_context_employee.name": "Ana"}], "meta": {"total": 1}})
    rows = make_sdk(recorder).reports.query(
        {
            "from": BI_TABLES["employees"],
            "select": [{"field": "core_context_employee.name"}],
            "where": [{"field": "schedule_context_check.date", "operation": BI_TEMPORAL["today"]}],
            "limit": 10,
        }
    )
    assert rows == [{"core_context_employee.name": "Ana"}]
    request = recorder.last
    assert str(request.url) == "https://gateway.sesametime.com/analytics/report-query"
    assert request.headers["x-company-id"] == "company-1"
    body = json.loads(request.content)
    assert body["from"] == "core_context_employee"
    assert body["where"] == [{"field": "schedule_context_check.date", "operation": "TODAY"}]
    assert body["limit"] == 10
    assert body["offset"] == 0


def test_query_accepts_a_bi_query_model():
    recorder = Recorder([{"n": 1}])
    query = BiQuery.model_validate({"from": "core_context_employee", "select": [{"field": "core_context_employee.id"}]})
    assert make_sdk(recorder).reports.query(query) == [{"n": 1}]
