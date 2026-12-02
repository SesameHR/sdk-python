"""Runs the shared contract cases (contract/cases/**/*.json) against this SDK.

The same cases run against the TS SDK in contract/js/run.mjs; see contract/README.md.
"""

from __future__ import annotations

import base64
import json
import os
import re
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

import sesamehr
from sesamehr import SesameSDK

CONTRACT_DIR = Path(__file__).resolve().parent.parent / "contract"
DEFAULT_CONFIG = {
    "token": "test-token",
    "region": "EU1",
    "companyId": "company-1",
    "employeeId": "employee-1",
}
DEFAULT_RESPONSES = [{"status": 200, "json": {"data": []}}]


def _load_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for path in sorted((CONTRACT_DIR / "cases").rglob("*.json")):
        for case in json.loads(path.read_text()):
            case["_file"] = str(path.relative_to(CONTRACT_DIR))
            cases.append(case)
    return cases


def _known_divergences() -> dict[str, dict[str, str]]:
    known: dict[str, dict[str, str]] = {}
    for path in sorted((CONTRACT_DIR / "known-divergences").glob("*.json")):
        known.update(json.loads(path.read_text()))
    return known


CASES = _load_cases()
KNOWN = _known_divergences()


def _params() -> list[Any]:
    params = []
    for case in CASES:
        marks = []
        known = KNOWN.get(case["id"])
        if known and known.get("side") == "py":
            marks.append(pytest.mark.xfail(reason=known.get("reason", ""), strict=True))
        params.append(pytest.param(case, id=case["id"], marks=marks))
    return params


def _snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def _py_config(case: dict[str, Any]) -> dict[str, Any]:
    """The case's TS config (camelCase, timeout in ms) as SesameSDK keyword arguments."""
    merged = {**DEFAULT_CONFIG, **case.get("config", {})}
    config = {_snake(key): value for key, value in merged.items()}
    if config.get("timeout") is not None:
        config["timeout"] = config["timeout"] / 1000
    return config


def _materialize(value: Any) -> Any:
    """Argument markers: `{"$bytes": b64}` -> bytes, `{"$tuple": [...]}` -> tuple."""
    if isinstance(value, list):
        return [_materialize(item) for item in value]
    if isinstance(value, dict):
        if "$bytes" in value:
            return base64.b64decode(value["$bytes"])
        if "$tuple" in value:
            return tuple(_materialize(item) for item in value["$tuple"])
        return {key: _materialize(item) for key, item in value.items()}
    return value


def _response(spec: dict[str, Any], request: httpx.Request) -> httpx.Response:
    if spec.get("error") == "connection":
        raise httpx.ConnectError("connection refused", request=request)
    if spec.get("error") == "timeout":
        raise httpx.ReadTimeout("timed out", request=request)
    if "error" in spec:
        raise ValueError(f"unknown response error kind: {spec['error']}")
    status = spec.get("status", 200)
    if "json" in spec:
        return httpx.Response(status, json=spec["json"])
    if "bytes" in spec:
        return httpx.Response(status, content=base64.b64decode(spec["bytes"]))
    return httpx.Response(status, text=spec.get("body", ""))


class _Server:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = responses or DEFAULT_RESPONSES
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        request.read()
        index = min(len(self.requests), len(self.responses) - 1)
        self.requests.append(request)
        return _response(self.responses[index], request)


def _resolve(root: Any, dotted: str) -> Any:
    target = root
    for part in dotted.split("."):
        target = getattr(target, part)
    return target


def _normalize(value: Any) -> Any:
    if isinstance(value, SesameSDK):
        return "$SesameSDK"
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json", by_alias=True, exclude_unset=True)
    if isinstance(value, (bytes, bytearray)):
        return {"$bytes": base64.b64encode(value).decode()}
    if isinstance(value, (list, tuple)):
        return [_normalize(item) for item in value]
    if isinstance(value, dict):
        return {key: _normalize(item) for key, item in value.items()}
    return value


def _same(actual: Any, expected: Any) -> bool:
    """JSON equality as JS sees it: unlike Python's `==`, `True` is not `1`."""
    if isinstance(actual, bool) or isinstance(expected, bool):
        return type(actual) is type(expected) and actual == expected
    if isinstance(actual, dict) and isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(_same(actual[k], expected[k]) for k in actual)
    if isinstance(actual, list) and isinstance(expected, list):
        return len(actual) == len(expected) and all(_same(a, e) for a, e in zip(actual, expected))
    if isinstance(actual, (dict, list)) or isinstance(expected, (dict, list)):
        return False
    return actual == expected


def _call(case: dict[str, Any], transport: httpx.MockTransport) -> Any:
    spec = case["py"]
    args = _materialize(spec.get("args", []))
    kwargs = _materialize(spec.get("kwargs", {}))
    call = spec["call"]
    if call.startswith("SesameSDK."):
        method = getattr(SesameSDK, call.removeprefix("SesameSDK."))
        return method(*args, **kwargs, transport=transport)
    if call.startswith("module."):
        function = getattr(sesamehr, call.removeprefix("module."))
        return function(*args, **kwargs, transport=transport)
    root: Any = SesameSDK(transport=transport, **_py_config(case))
    for step in spec.get("via", []):
        root = _resolve(root, step["call"])(*_materialize(step.get("args", [])), **_materialize(step.get("kwargs", {})))
    return _resolve(root, call)(*args, **kwargs)


def _check_request(index: int, actual: httpx.Request, expected: dict[str, Any]) -> None:
    where = f"request #{index}"
    if "method" in expected:
        assert actual.method == expected["method"], f"{where}: method"
    if "url" in expected:
        url = str(actual.url.copy_with(query=None))
        assert url == expected["url"], f"{where}: url"
    if "query" in expected:
        got = sorted([key, value] for key, value in actual.url.params.multi_items())
        assert got == sorted(expected["query"]), f"{where}: query"
    for name, value in expected.get("headers", {}).items():
        assert actual.headers.get(name) == value, f"{where}: header {name}"
    if "json" in expected:
        try:
            body = json.loads(actual.content) if actual.content else None
        except ValueError:
            body = f"<non-JSON body: {actual.content[:120]!r}>"
        assert _same(body, expected["json"]), f"{where}: json body {body!r}"
    for needle in expected.get("bodyContains", []):
        assert needle.encode() in actual.content, f"{where}: body lacks {needle!r}"


def _check_error(error: sesamehr.SesameError, expected: dict[str, Any]) -> None:
    assert type(error).__name__ == expected["name"], f"error class ({error})"
    if "status" in expected:
        assert error.status == expected["status"], "error status"
    if "message" in expected:
        assert error.message == expected["message"], "error message"
    if "errors" in expected:
        assert _same(_normalize(getattr(error, "errors", None)), expected["errors"]), "error errors"


@pytest.fixture
def utc() -> Iterator[None]:
    """Both runners pin the local time zone to UTC so a frozen `now` is the same day everywhere."""
    if not hasattr(time, "tzset"):  # pragma: no cover - Windows
        yield
        return
    previous = os.environ.get("TZ")
    os.environ["TZ"] = "UTC"
    time.tzset()
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = previous
        time.tzset()


def test_case_ids_are_unique() -> None:
    seen: dict[str, str] = {}
    for case in CASES:
        assert case.get("id"), f"case without id in {case['_file']}"
        assert case["id"] not in seen, f"duplicate id {case['id']} ({seen.get(case['id'])}, {case['_file']})"
        seen[case["id"]] = case["_file"]


@pytest.mark.parametrize("case", _params())
def test_contract(case: dict[str, Any], monkeypatch: pytest.MonkeyPatch, utc: None) -> None:
    monkeypatch.setattr(sesamehr.retry.time, "sleep", lambda _seconds: None)
    server = _Server(case.get("responses", []))
    transport = httpx.MockTransport(server)
    expect = case.get("expect", {})

    traveller = None
    if case.get("now"):
        time_machine = pytest.importorskip("time_machine")
        # Python 3.10's fromisoformat rejects a trailing "Z".
        now = datetime.fromisoformat(case["now"].replace("Z", "+00:00"))
        traveller = time_machine.travel(now, tick=False)
        traveller.start()
    try:
        if "error" in expect:
            with pytest.raises(sesamehr.SesameError) as info:
                _call(case, transport)
            _check_error(info.value, expect["error"])
            result = None
        else:
            result = _call(case, transport)
    finally:
        if traveller is not None:
            traveller.stop()

    if "requests" in expect:
        assert len(server.requests) == len(expect["requests"]), "number of requests"
        for index, (actual, expected) in enumerate(zip(server.requests, expect["requests"])):
            _check_request(index, actual, expected)
    if "result" in expect and "error" not in expect:
        normalized = _normalize(result)
        assert _same(normalized, expect["result"]), f"result {normalized!r}"
