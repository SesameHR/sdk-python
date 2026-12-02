import json

import httpx
import pytest
from conftest import Recorder, make_sdk

import sesamehr


def test_send_push_calls_endpoint_with_payload():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    ok = sdk.notifications.send_push(
        employee_id="emp-1", title="Order ready", message="Your order is ready", application_id="app-123"
    )

    assert ok is True
    assert recorder.last.url.path == "/private/notification/v1/external-push-notifications"
    assert json.loads(recorder.last.content) == {
        "employeeId": "emp-1",
        "title": "Order ready",
        "message": "Your order is ready",
        "clickAction": "ApiPushNotificationSent",
        "clickActionPayload": {"id": "app-123", "employeeId": ""},
    }


def test_send_push_returns_false_on_api_error():
    sdk = make_sdk(lambda request: httpx.Response(401, json={"message": "Unauthorized"}))

    assert sdk.notifications.send_push(employee_id="e", title="T", message="M", application_id="a") is False


def test_send_push_rethrows_non_api_errors(monkeypatch):
    monkeypatch.setattr(sesamehr.retry.time, "sleep", lambda _seconds: None)

    def fail(request):
        raise httpx.ConnectError("Network failure")

    sdk = make_sdk(fail)

    with pytest.raises(sesamehr.SesameConnectionError):
        sdk.notifications.send_push(employee_id="e", title="T", message="M", application_id="a")


def test_list_calls_get_notifications_without_query():
    recorder = Recorder({"data": [{"id": "n-1", "status": "unread", "triggerEntityReference": {"type": "x"}}]})
    sdk = make_sdk(recorder)

    entries = sdk.notifications.list()

    assert recorder.last.method == "GET"
    assert recorder.last.url.path == "/api/v3/notifications"
    assert recorder.last.url.query == b""
    assert entries[0].status == "unread"
    assert entries[0].trigger_entity_reference == {"type": "x"}


def test_list_forwards_filters_and_operator_params():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.notifications.list(
        status="unread",
        trigger_entity_reference_type="evaluation",
        params={"title[in]": ["A", "B"]},
    )

    assert sorted(recorder.last.url.params.multi_items()) == [
        ("status", "unread"),
        ("title[in][]", "A"),
        ("title[in][]", "B"),
        ("triggerEntityReferenceType", "evaluation"),
    ]


def test_payroll_calls_get_notifications_payroll():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.notifications.payroll(page=2, items_per_page=10)

    assert recorder.last.url.path == "/api/v3/notifications-payroll"
    assert sorted(recorder.last.url.params.multi_items()) == [("itemsPerPage", "10"), ("page", "2")]


def test_get_fetches_a_single_notification():
    recorder = Recorder({"data": {"id": "notif-9", "title": "Hi"}})
    sdk = make_sdk(recorder)

    entry = sdk.notifications.get("notif-9")

    assert recorder.last.url.path == "/api/v3/notifications/notif-9"
    assert entry.title == "Hi"


def test_mark_as_read_patches_a_single_notification_without_body():
    recorder = Recorder(lambda request: httpx.Response(204))
    sdk = make_sdk(recorder)

    assert sdk.notifications.mark_as_read("notif-9") is None

    assert recorder.last.method == "PATCH"
    assert recorder.last.url.path == "/api/v3/notifications/notif-9"
    assert recorder.last.content == b""


def test_mark_all_as_read_patches_the_collection():
    recorder = Recorder(lambda request: httpx.Response(204))
    sdk = make_sdk(recorder)

    sdk.notifications.mark_all_as_read()

    assert recorder.last.method == "PATCH"
    assert recorder.last.url.path == "/api/v3/notifications"
