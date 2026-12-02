"""Structure of the generated Private API surface (src/sesamehr/private, scripts/gen_private).

The request/response behaviour of every method is covered by the shared contract cases
(contract/cases/private/*.json, run by tests/test_contract.py and contract/js/run.mjs).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from functools import cached_property
from pathlib import Path

import httpx
import pytest

from sesamehr import SesameSDK
from sesamehr._unset import UNSET
from sesamehr.private import PrivateApiModule
from sesamehr.private._accessors import PrivateContextsMixin
from sesamehr.private._base import PrivateModel, coalesce, encode, js_get, js_string, parse
from sesamehr.private.list_filters import join_list_filters

ROOT = Path(__file__).resolve().parents[2]
ACCESSORS = [name for name, value in vars(PrivateContextsMixin).items() if isinstance(value, cached_property)]
BASE_PATH = re.compile(r"^/(private/[a-z-]+/v\d+|api/v3)$")


def _sdk(handler=None, **config: str) -> SesameSDK:
    transport = httpx.MockTransport(handler or (lambda request: httpx.Response(200, json={"data": {}})))
    settings = {"token": "test-token", "region": "EU1", "company_id": "company-1", "employee_id": "employee-1"}
    return SesameSDK(transport=transport, **{**settings, **config})


def _modules(sdk: SesameSDK) -> dict[str, PrivateApiModule]:
    found: dict[str, PrivateApiModule] = {}
    for name in ACCESSORS:
        target = getattr(sdk, name)
        if isinstance(target, PrivateApiModule):
            found[name] = target
            continue
        for field, module in vars(target).items():
            assert isinstance(module, PrivateApiModule), f"{name}.{field}"
            found[f"{name}.{field}"] = module
    return found


def test_accessors_mirror_the_ts_sdk_fields() -> None:
    # 40 bounded contexts + frontMetaData; TS camelCase field names in snake_case.
    assert len(ACCESSORS) == 41
    for name in ["front_meta_data", "core", "schedule", "contract_context", "document_context",
                 "recruitment_context", "community_context", "one_to_one", "market_place", "ai"]:
        assert name in ACCESSORS


def test_every_accessor_resolves_to_modules_with_a_base_path() -> None:
    modules = _modules(_sdk())
    assert len(modules) == 277  # 276 context modules + FrontMetaDataModule
    for path, module in modules.items():
        assert BASE_PATH.match(module.base_path), f"{path}: {module.base_path}"


def test_accessors_are_cached_per_instance() -> None:
    sdk = _sdk()
    assert sdk.agenda is sdk.agenda
    assert _sdk().agenda is not sdk.agenda


def test_actor_scoped_sdk_gets_its_own_contexts() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(204)

    sdk = _sdk(handler)
    acting = sdk.as_("employee-2")
    assert acting.agenda is not sdk.agenda

    acting.agenda.agenda.remove("event-1")
    sdk.agenda.agenda.remove("event-1")
    assert [r.headers["esid"] for r in seen] == ["employee-2", "employee-1"]
    assert str(seen[0].url) == "https://back-eu1.sesametime.com/private/agenda/v1/agenda-events/event-1"


def _run(code: str) -> None:
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT)
    assert result.returncode == 0, result.stderr


def test_import_sesamehr_does_not_import_the_contexts() -> None:
    _run(
        "import sys, sesamehr\n"
        "sdk = sesamehr.SesameSDK(token='t', region='EU1', company_id='c', employee_id='e')\n"
        "loaded = [m for m in sys.modules if m.startswith('sesamehr.private.')]\n"
        "assert set(loaded) <= {'sesamehr.private._base', 'sesamehr.private._accessors'}, loaded\n"
        "sdk.agenda\n"
        "assert 'sesamehr.private.agenda' in sys.modules\n"
        "assert 'sesamehr.private.core' not in sys.modules\n"
    )


def test_js_helpers() -> None:
    assert encode("a b/é?") == "a%20b%2F%C3%A9%3F"
    assert encode("-_.!~*'()") == "-_.!~*'()"
    assert encode(True) == "true"
    assert js_string(1.0) == "1"
    assert js_string(None) == "null"
    assert js_string(UNSET) == "undefined"
    assert coalesce(UNSET, 1) == 1
    assert coalesce(None, 1) == 1
    assert coalesce(0, 1) == 0
    assert js_get({"a": 1}, "a") == 1
    assert js_get({"a": 1}, "b") is UNSET
    assert js_get(None, "a") is UNSET


def test_join_list_filters() -> None:
    params = {"status[in]": ["active", None, 2], "ids[notIn]": [], "name": ["x"], "page": 1}
    assert join_list_filters(params) == {"status[in]": "active,,2", "ids[notIn]": "", "name": ["x"], "page": 1}


def test_models_are_lenient_like_the_ts_cast() -> None:
    from sesamehr.private.employee_small import ApiEmployeeSmall

    employee = parse(ApiEmployeeSmall, {
        "id": 7,
        "imageProfileURL": "https://img",
        "organizationChartManager": [],
        "unknownField": {"kept": True},
    })
    assert isinstance(employee, PrivateModel)
    assert employee.image_profile_url == "https://img"
    assert employee.organization_chart_manager == []  # PHP's empty "object", kept as sent
    assert employee.model_dump(by_alias=True, exclude_unset=True)["unknownField"] == {"kept": True}
    # A payload that does not fit the declared shape comes back unchanged.
    assert parse(list[ApiEmployeeSmall], {"not": "a list"}) == {"not": "a list"}
    assert parse(ApiEmployeeSmall, None) is None


@pytest.mark.skipif(
    shutil.which("node") is None or not (ROOT / "scripts/gen_private/node_modules/typescript").exists(),
    reason="generator deps not installed (npm ci --prefix scripts/gen_private)",
)
def test_generated_code_matches_the_generator() -> None:
    result = subprocess.run(
        ["node", "scripts/gen_private/generate.mjs", "--check"], capture_output=True, text=True, cwd=ROOT
    )
    assert result.returncode == 0, result.stderr or result.stdout


def test_private_cases_cover_every_method() -> None:
    ids = set()
    for path in (ROOT / "contract/cases/private").glob("*.json"):
        ids.update(case["py"]["call"] for case in json.loads(path.read_text()))
    sdk = _sdk()
    methods = {
        f"{path}.{name}"
        for path, module in _modules(sdk).items()
        for name, value in vars(type(module)).items()
        if callable(value) and not name.startswith("_")
    }
    assert methods - ids == set()
