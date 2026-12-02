import json
import re

import httpx
import pytest

from sesamehr import BiClient, SesameError
from sesamehr.config import SesameConfig, resolve_config

from conftest import Recorder


def make_bi(handler):
    config = resolve_config(
        SesameConfig(token="test-token", region="EU1", company_id="company-1", employee_id="employee-1")
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return BiClient(config, client)


def test_url_and_headers():
    recorder = Recorder(lambda request: httpx.Response(200, json=[]))
    bi = make_bi(recorder)
    bi.query({"from": "core_context_employee", "select": [{"field": "core_context_employee.name"}]})

    request = recorder.last
    assert request.url == "https://gateway.sesametime.com/analytics/report-query"
    assert request.headers["Authorization"] == "Bearer test-token"
    assert request.headers["x-company-id"] == "company-1"
    assert request.headers["X-Bi-Version"] == "2"
    assert request.headers["X-Region"] == "eu1"
    assert request.headers["CSID"] == "company-1"
    assert request.headers["ESID"] == "employee-1"


def test_body_shape_with_defaults():
    recorder = Recorder(lambda request: httpx.Response(200, json=[]))
    bi = make_bi(recorder)
    bi.query(
        {
            "from": "core_context_employee",
            "select": [{"field": "core_context_employee.name", "alias": "name"}],
        }
    )

    body = json.loads(recorder.last.content)
    assert body == {
        "from": "core_context_employee",
        "select": [
            {
                "field": "core_context_employee.name",
                "aggregate": None,
                "alias": "name",
                "placeholder": None,
                "format": None,
            }
        ],
        "where": [],
        "group_by": [],
        "order_by": [],
        "limit": 50,
        "offset": 0,
        "periodicity": None,
        "period_from": None,
        "period_to": None,
    }


def test_where_normalization():
    recorder = Recorder(lambda request: httpx.Response(200, json=[]))
    bi = make_bi(recorder)
    bi.query(
        {
            "from": "schedule_context_check",
            "select": [{"field": "schedule_context_check.date"}],
            "where": [
                {"field": "schedule_context_check.check_in_check_datetime", "operation": "TODAY"},
                {"field": "schedule_context_check.date", "operator": ">=", "value": "2026-01-01"},
                {"field": "core_context_employee.work_status", "operator": "IN", "value": ["online", "remote"]},
            ],
            "group_by": ["schedule_context_check.date"],
            "order_by": [{"field": "date", "direction": "DESC"}, {"field": "name"}],
            "limit": 10,
            "offset": 5,
        }
    )

    body = json.loads(recorder.last.content)
    assert body["where"] == [
        {"field": "schedule_context_check.check_in_check_datetime", "operation": "TODAY"},
        {"field": "schedule_context_check.date", "operator": ">=", "value": "2026-01-01"},
        {"field": "core_context_employee.work_status", "operator": "IN", "value": ["online", "remote"]},
    ]
    assert body["group_by"] == ["schedule_context_check.date"]
    assert body["order_by"] == [
        {"field": "date", "direction": "DESC"},
        {"field": "name", "direction": "ASC"},
    ]
    assert body["limit"] == 10
    assert body["offset"] == 5


def test_returns_rows():
    rows = [{"name": "Ana"}, {"name": "Luis"}]
    bi = make_bi(lambda request: httpx.Response(200, json=rows))
    result = bi.query({"from": "core_context_employee", "select": [{"field": "core_context_employee.name"}]})
    assert result == rows


def test_unwraps_v2_envelope():
    rows = [{"name": "Ana"}, {"name": "Luis"}]
    payload = {"data": rows, "meta": {"total": 2, "limit": 50, "offset": 0}}
    bi = make_bi(lambda request: httpx.Response(200, json=payload))
    result = bi.query({"from": "core_context_employee", "select": [{"field": "core_context_employee.name"}]})
    assert result == rows


@pytest.mark.parametrize(
    ("payload", "shape"),
    [
        ({"message": "ok"}, "object with keys [message]"),
        ({"data": None, "meta": {}}, "object with keys [data, meta], data is null"),
        ("rows", "str"),
        (None, "null"),
    ],
)
def test_rejects_unexpected_shape(payload, shape):
    body = json.dumps(payload).encode()
    bi = make_bi(lambda request: httpx.Response(200, content=body))
    with pytest.raises(SesameError, match=re.escape(f"unexpected response shape ({shape})")):
        bi.query({"from": "core_context_employee", "select": [{"field": "core_context_employee.name"}]})


def _bi(handler, **overrides):
    config = {"token": "test-token", "region": "EU1", "company_id": "company-1", "employee_id": "employee-1", **overrides}
    return BiClient(resolve_config(SesameConfig(**config)), httpx.Client(transport=httpx.MockTransport(handler)))


QUERY = {"from": "core_context_employee", "select": [{"field": "core_context_employee.name"}]}


@pytest.mark.parametrize("overrides", [{"region": "SQ1"}, {"region": "EU1", "environment": "development"}])
def test_development_blocks_bi_against_the_production_gateway(overrides):
    recorder = Recorder(lambda request: httpx.Response(200, json=[]))
    with pytest.raises(SesameError, match="not available in development") as info:
        _bi(recorder, **overrides).query(QUERY)
    assert type(info.value) is SesameError
    assert recorder.requests == []


def test_development_allows_bi_against_an_explicit_dev_gateway():
    recorder = Recorder(lambda request: httpx.Response(200, json={"data": [{"name": "Ana"}], "meta": {}}))
    rows = _bi(recorder, region="SQ1", bi_base_url="https://gateway-sqx.sesametime.com").query(QUERY)
    assert rows == [{"name": "Ana"}]
    assert recorder.last.url == "https://gateway-sqx.sesametime.com/analytics/report-query"
    assert recorder.last.headers["X-Region"] == "sq1"
    assert recorder.last.headers["X-Bi-Version"] == "2"


def test_explicit_production_on_sq_region_queries_the_default_gateway():
    recorder = Recorder(lambda request: httpx.Response(200, json=[]))
    _bi(recorder, region="SQ1", environment="production").query(QUERY)
    assert recorder.last.url == "https://gateway.sesametime.com/analytics/report-query"


def test_query_raw_returns_the_envelope_untouched():
    payload = {"data": [{"name": "Ana"}], "meta": {"hasMore": True}}
    recorder = Recorder(lambda request: httpx.Response(200, json=payload))
    bi = _bi(recorder)
    assert bi.query_raw(QUERY) == payload
    assert recorder.last.headers["X-Bi-Version"] == "2"
    assert bi.query(QUERY) == [{"name": "Ana"}]


def test_query_raw_keeps_the_development_guard():
    recorder = Recorder(lambda request: httpx.Response(200, json=[]))
    with pytest.raises(SesameError, match="not available in development"):
        _bi(recorder, region="SQ1").query_raw(QUERY)
    assert recorder.requests == []
