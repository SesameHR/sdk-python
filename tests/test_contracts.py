import json
from datetime import datetime, timezone

import httpx
import pytest

from conftest import Recorder, make_sdk


def bi_recorder() -> Recorder:
    return Recorder(lambda request: httpx.Response(200, json=[]))


def bi_body(recorder: Recorder) -> dict:
    return json.loads(recorder.last.content)


def test_list_queries_contract_table():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.contracts.list()

    body = bi_body(recorder)
    assert body["from"] == "contract_context_contract"
    assert body["where"] == []
    assert body["limit"] == 50


def test_list_applies_status_filter():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.contracts.list(status="active")

    assert {"field": "contract_context_contract.status", "operator": "=", "value": "active"} in bi_body(recorder)["where"]


def test_active_is_list_with_status_active():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.contracts.active()

    assert {"field": "contract_context_contract.status", "operator": "=", "value": "active"} in bi_body(recorder)["where"]


def test_expiring_soon_filters_by_utc_date_range_and_active_status():
    time_machine = pytest.importorskip("time_machine")
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    # 23:30 UTC: the TS SDK takes both bounds from toISOString() (UTC), so the
    # local calendar day must not leak in.
    # A tz-aware datetime: Python 3.10's fromisoformat (used by time_machine) rejects "Z".
    with time_machine.travel(datetime(2026, 6, 10, 23, 30, tzinfo=timezone.utc), tick=False):
        sdk.contracts.expiring_soon(30)

    where = bi_body(recorder)["where"]
    assert {"field": "contract_context_contract.status", "operator": "=", "value": "active"} in where
    end_dates = [item for item in where if item["field"] == "contract_context_contract.end_date"]
    assert end_dates == [
        {"field": "contract_context_contract.end_date", "operator": ">=", "value": "2026-06-10"},
        {"field": "contract_context_contract.end_date", "operator": "<=", "value": "2026-07-10"},
    ]


def test_by_type_groups_by_contract_type():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.contracts.by_type()

    assert "contract_context_contract_type.name" in bi_body(recorder)["group_by"]


def test_status_summary_groups_by_status():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.contracts.status_summary()

    assert "contract_context_contract.status" in bi_body(recorder)["group_by"]


def test_list_passes_employee_filter():
    recorder = bi_recorder()
    sdk = make_sdk(recorder)

    sdk.contracts.list(employee="maria")

    assert {"field": "core_context_employee.name", "operator": "LIKE", "value": "%maria%"} in bi_body(recorder)["where"]
