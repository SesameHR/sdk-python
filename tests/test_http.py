import json

import httpx
import pytest

from sesamehr import SesameApiError
from sesamehr.config import SesameConfig, resolve_config
from sesamehr.http import HttpClient, _build_params, _drop_none

from conftest import Recorder


def make_http(handler):
    config = resolve_config(
        SesameConfig(token="test-token", region="EU1", company_id="company-1", employee_id="employee-1")
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return HttpClient(config, client)


def test_get_sends_auth_and_tenant_headers():
    recorder = Recorder({"data": []})
    http = make_http(recorder)
    http.get("/api/v3/things")

    request = recorder.last
    assert request.url == "https://back-eu1.sesametime.com/api/v3/things"
    assert request.headers["Authorization"] == "Bearer test-token"
    assert request.headers["Accept"] == "application/json"
    assert request.headers["CSID"] == "company-1"
    assert request.headers["ESID"] == "employee-1"


def test_get_data_unwraps_envelope():
    recorder = Recorder({"data": [{"id": "1"}]})
    http = make_http(recorder)
    assert http.get_data("/api/v3/things") == [{"id": "1"}]


def test_param_serialization():
    assert _build_params(None) is None
    assert _build_params({"skip": None}) is None
    assert _build_params(
        {"limit": 20, "flag": True, "off": False, "ids": ["a", "b"], "skip": None}
    ) == [("limit", "20"), ("flag", "true"), ("off", "false"), ("ids[]", "a"), ("ids[]", "b")]


def test_query_params_in_url():
    recorder = Recorder({"data": []})
    http = make_http(recorder)
    http.get("/api/v3/things", {"limit": 5, "archivedAt[null]": True, "tags": ["x", "y"]})

    params = recorder.last.url.params
    assert params["limit"] == "5"
    assert params["archivedAt[null]"] == "true"
    assert params.get_list("tags[]") == ["x", "y"]


def test_post_drops_none_and_sets_content_type():
    recorder = Recorder({"data": {"id": "1"}})
    http = make_http(recorder)
    http.post("/api/v3/things", {"a": 1, "b": None, "nested": {"x": None, "y": 2}})

    request = recorder.last
    assert request.headers["Content-Type"] == "application/json"
    assert json.loads(request.content) == {"a": 1, "nested": {"y": 2}}


def test_post_without_body_has_no_content():
    recorder = Recorder({"data": {}})
    http = make_http(recorder)
    http.post("/api/v3/approve/123")
    assert recorder.last.content == b""


def test_drop_none_keeps_falsy_values():
    assert _drop_none({"a": 0, "b": "", "c": False, "d": None}) == {"a": 0, "b": "", "c": False}


def test_api_error_mapping():
    def handler(request):
        return httpx.Response(422, json={"error": {"message": "nope", "errors": ["bad field"]}})

    http = make_http(handler)
    with pytest.raises(SesameApiError) as exc_info:
        http.get("/api/v3/things")

    assert exc_info.value.status == 422
    assert exc_info.value.message == "nope"
    assert exc_info.value.errors == ["bad field"]


def test_api_error_with_invalid_json_body():
    def handler(request):
        return httpx.Response(404, text="not json")

    http = make_http(handler)
    with pytest.raises(SesameApiError) as exc_info:
        http.get("/api/v3/things")
    assert exc_info.value.message == "Sesame API error: HTTP 404"


def test_empty_body_returns_none():
    def handler(request):
        return httpx.Response(204)

    http = make_http(handler)
    assert http.delete("/api/v3/things/1") is None


def test_retries_on_5xx(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    attempts = []

    def handler(request):
        attempts.append(1)
        if len(attempts) < 2:
            return httpx.Response(503, json={"message": "unavailable"})
        return httpx.Response(200, json={"data": "ok"})

    http = make_http(handler)
    assert http.get("/api/v3/things") == {"data": "ok"}
    assert len(attempts) == 2


def test_query_values_stringified_like_js():
    assert _build_params({"a": 1.0, "b": 2.5, "c": [True, None, 3.0]}) == [
        ("a", "1"),
        ("b", "2.5"),
        ("c[]", "true"),
        ("c[]", "null"),
        ("c[]", "3"),
    ]


def test_query_scalar_overwrites_earlier_pair_like_url_search_params_set():
    # {ids: ['a'], 'ids[]': 'b'} -> URLSearchParams.set('ids[]', 'b') replaces the appended pair.
    assert _build_params({"ids": ["a", "c"], "x": "1", "ids[]": "b"}) == [("ids[]", "b"), ("x", "1")]


def test_tenant_headers_on_every_request_kind():
    recorder = Recorder({"data": {}})
    http = make_http(recorder)
    http.get("/a")
    http.post("/b", {"x": 1})
    http.put("/c", {"x": 1})
    http.patch("/d", {"x": 1})
    http.delete("/e")
    http.get_array_buffer("/f")
    http.upload("/g", data={"name": "x"})
    for request in recorder.requests:
        assert request.headers["CSID"] == "company-1", request.url
        assert request.headers["ESID"] == "employee-1", request.url
        assert request.headers["Authorization"] == "Bearer test-token"
    assert [r.method for r in recorder.requests] == ["GET", "POST", "PUT", "PATCH", "DELETE", "GET", "POST"]
    assert recorder.requests[5].headers["Accept"] == "*/*"


def test_tenant_headers_omitted_when_empty():
    config = resolve_config(SesameConfig(token="t", region="EU1", company_id="", employee_id=""))
    recorder = Recorder({"data": []})
    HttpClient(config, httpx.Client(transport=httpx.MockTransport(recorder))).get("/a")
    assert "CSID" not in recorder.last.headers
    assert "ESID" not in recorder.last.headers


@pytest.mark.parametrize("method", ["PUT", "PATCH"])
def test_upload_with_method(method):
    recorder = Recorder({"data": {"id": "1"}})
    http = make_http(recorder)
    http.upload("/api/v3/files/1", files={"document": ("a.txt", b"hello")}, method=method)
    request = recorder.last
    assert request.method == method
    assert request.headers["Content-Type"].startswith("multipart/form-data")
    assert b'name="document"; filename="a.txt"' in request.content


def test_upload_plain_fields_stay_multipart_and_js_stringified():
    recorder = Recorder({"data": {}})
    http = make_http(recorder)
    http.upload("/api/v3/form", data={"flag": True, "n": 1.0})
    assert recorder.last.headers["Content-Type"].startswith("multipart/form-data")
    assert b'name="flag"\r\n\r\ntrue\r\n' in recorder.last.content
    assert b'name="n"\r\n\r\n1\r\n' in recorder.last.content


def test_get_array_buffer_returns_bytes_and_maps_errors():
    http = make_http(lambda request: httpx.Response(200, content=b"\x00\x01xlsx"))
    assert http.get_array_buffer("/export", {"format": "xlsx"}) == b"\x00\x01xlsx"

    failing = make_http(lambda request: httpx.Response(403, json={"message": "Forbidden"}))
    with pytest.raises(SesameApiError) as info:
        failing.get_array_buffer("/export")
    assert (info.value.status, info.value.message) == (403, "Forbidden")


def test_delete_with_body():
    recorder = Recorder({"data": {}})
    http = make_http(recorder)
    http.delete("/api/v3/things", {"ids": ["1", "2"]})
    assert recorder.last.method == "DELETE"
    assert recorder.last.headers["Content-Type"] == "application/json"
    assert json.loads(recorder.last.content) == {"ids": ["1", "2"]}


def test_explicit_null_kept_with_drop_none_false():
    recorder = Recorder({"data": {}})
    http = make_http(recorder)
    http.patch("/x", {"a": None, "b": {"c": None}}, drop_none=False)
    assert json.loads(recorder.last.content) == {"a": None, "b": {"c": None}}


def test_422_field_errors_surface_through_http():
    def handler(request):
        return httpx.Response(
            422,
            json={"error": {"status": 422, "message": "Unprocessable entity", "errors": {"companyId": ["Not null."]}}},
        )

    with pytest.raises(SesameApiError) as info:
        make_http(handler).post("/api/v3/things", {"x": 1})
    assert info.value.message == "Unprocessable entity: companyId: Not null."
    assert info.value.errors == [{"field": "companyId", "message": "Not null."}]


def test_invalid_json_success_body_is_a_retried_connection_error(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(200, text="<html>")

    from sesamehr import SesameConnectionError

    with pytest.raises(SesameConnectionError):
        make_http(handler).get("/x")
    assert len(calls) == 3
