"""SesameSDK core: as_() actor scoping, environment, lifecycle, export surface."""

import httpx
import pytest

import sesamehr
from sesamehr import SesameConfig, SesameConnectionError, SesameError, SesameSDK

from conftest import Recorder, make_sdk


def _headers(recorder: Recorder) -> httpx.Headers:
    return recorder.last.headers


def test_as_sends_the_overridden_esid(recorder):
    sdk = make_sdk(recorder)
    sdk.as_("employee-2")._http.get("/public/core/v3/departments")
    assert _headers(recorder)["ESID"] == "employee-2"
    assert _headers(recorder)["CSID"] == "company-1"


def test_as_overrides_csid_when_company_given(recorder):
    sdk = make_sdk(recorder)
    sdk.as_("employee-2", company_id="company-2")._http.get("/x")
    assert _headers(recorder)["ESID"] == "employee-2"
    assert _headers(recorder)["CSID"] == "company-2"


def test_as_leaves_the_original_untouched(recorder):
    sdk = make_sdk(recorder)
    sdk.as_("employee-2", company_id="company-2")
    sdk._http.get("/x")
    assert _headers(recorder)["ESID"] == "employee-1"
    assert _headers(recorder)["CSID"] == "company-1"
    assert sdk.config.employee_id == "employee-1"


def test_as_memoizes_per_actor(recorder):
    sdk = make_sdk(recorder)
    assert sdk.as_("employee-2") is sdk.as_("employee-2")
    assert sdk.as_("employee-2") is not sdk.as_("employee-3")
    # The company override is part of the key.
    assert sdk.as_("employee-2") is not sdk.as_("employee-2", company_id="company-2")
    # An explicit company equal to the current one is the same key as omitting it.
    assert sdk.as_("employee-2") is sdk.as_("employee-2", company_id="company-1")


def test_as_returns_self_for_the_current_actor(recorder):
    sdk = make_sdk(recorder)
    assert sdk.as_("employee-1") is sdk
    assert sdk.as_("employee-1", company_id="company-1") is sdk
    assert sdk.as_("employee-1", company_id="company-2") is not sdk


def test_as_chains_to_the_last_actor(recorder):
    sdk = make_sdk(recorder)
    acting = sdk.as_("employee-2", company_id="company-2").as_("employee-3")
    acting._http.get("/x")
    assert _headers(recorder)["ESID"] == "employee-3"
    # The company override of the first hop is kept by the second.
    assert _headers(recorder)["CSID"] == "company-2"


def test_as_keeps_the_rest_of_the_config():
    recorder = Recorder({"data": []})
    sdk = make_sdk(
        recorder,
        base_url="https://custom.example.com",
        bi_base_url="https://bi.example.com",
        timeout=5,
        environment="development",
    )
    derived = sdk.as_("employee-2")
    assert derived.config.model_dump() == {
        **sdk.config.model_dump(),
        "employee_id": "employee-2",
    }
    derived._http.get("/public/core/v3/departments")
    assert str(recorder.last.url) == "https://custom.example.com/public/core/v3/departments"
    assert _headers(recorder)["Authorization"] == "Bearer test-token"


def test_as_rebuilds_every_module_including_bi():
    recorder = Recorder(lambda request: httpx.Response(200, json={"data": [], "meta": {}}))
    sdk = make_sdk(recorder)
    derived = sdk.as_("employee-2", company_id="company-2")

    derived._bi.query({"from": "core_context_employee", "select": [{"field": "core_context_employee.name"}]})
    assert _headers(recorder)["ESID"] == "employee-2"
    assert _headers(recorder)["CSID"] == "company-2"
    assert _headers(recorder)["x-company-id"] == "company-2"

    for name, module in vars(sdk).items():
        if name.startswith("_") or name == "config":
            continue
        assert getattr(derived, name) is not module, name
        config = getattr(getattr(derived, name), "_config", None)
        if config is not None:
            assert config.employee_id == "employee-2", name


def test_as_caps_the_actor_cache_fifo(recorder):
    sdk = make_sdk(recorder)
    first = sdk.as_("actor-0")
    second = sdk.as_("actor-1")
    for index in range(2, 257):
        sdk.as_(f"actor-{index}")
    assert len(sdk._actors) == 256
    # actor-0 was evicted (oldest first), so it is rebuilt...
    assert sdk.as_("actor-0") is not first
    # ...which evicted actor-1 in turn; a cache hit does not refresh the order.
    assert sdk.as_("actor-1") is not second


def test_as_on_a_subclass_returns_the_subclass(recorder):
    class MySDK(SesameSDK):
        pass

    sdk = MySDK(transport=httpx.MockTransport(recorder), token="t", region="EU1", company_id="c", employee_id="e")
    assert isinstance(sdk.as_("e2"), MySDK)


def test_derived_instances_share_the_pool_and_do_not_close_it(recorder, monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    sdk = make_sdk(recorder)
    derived = sdk.as_("employee-2")
    with derived as acting:
        acting._http.get("/x")
    # Closing the derived instance left the shared pool open.
    sdk._http.get("/y")
    derived._http.get("/z")
    sdk.close()
    with pytest.raises(SesameConnectionError, match="client has been closed"):
        derived._http.get("/after-close")


def test_environment_kwarg_and_config_object():
    sdk = SesameSDK(token="t", region="SQ2", company_id="c", employee_id="e")
    assert sdk.config.environment == "development"
    assert sdk.config.base_url == "https://back-sq2.sesametime.com"

    prod = SesameSDK(token="t", region="SQ2", company_id="c", employee_id="e", environment="production")
    assert prod.config.environment == "production"

    from_config = SesameSDK(SesameConfig(token="t", region="EU1", company_id="c", employee_id="e", environment="development"))
    assert from_config.config.environment == "development"


def test_bi_backed_module_raises_in_development(recorder):
    sdk = make_sdk(recorder, region="SQ1")
    with pytest.raises(SesameError, match="not available in development"):
        sdk._bi.query({"from": "core_context_employee", "select": [{"field": "core_context_employee.name"}]})
    assert recorder.requests == []


# TS `src/index.ts` core exports (runtime values and types), minus the agreed
# idioms: `*Params`/`RetryOptions` (keyword args) and the OAuth helpers.
TS_CORE_EXPORTS = [
    "SesameSDK",
    "directLogin",
    "LoginResult",
    "EmployeeEntry",
    "verifyAutoLoginToken",
    "AutoLoginResult",
    "AutoLoginProfile",
    "resolveConfig",
    "SesameConfig",
    "ResolvedConfig",
    "SesameEnvironment",
    "Paginated",
    "PaginationMeta",
    "employeeFilter",
    "SesameError",
    "SesameApiError",
    "SesameConnectionError",
    "SesameValidationError",
    "HttpClient",
    "BiClient",
    "BiQuery",
    "BiSelectField",
    "BiWhereCondition",
    "BiOrderBy",
    "withRetry",
    "PrivateApiModule",
    "DepartmentsModule",
    "SalariesModule",
    "ScheduleTemplatesModule",
    "AnalyticsModule",
]


def _snake(name: str) -> str:
    out = "".join(f"_{char.lower()}" if char.isupper() else char for char in name)
    return out.lstrip("_")


@pytest.mark.parametrize("ts_name", TS_CORE_EXPORTS)
def test_core_export_surface(ts_name):
    # Classes/types keep their name; functions become snake_case.
    py_name = ts_name if ts_name[0].isupper() else _snake(ts_name)
    assert py_name in sesamehr.__all__
    assert hasattr(sesamehr, py_name)


def test_oauth_helpers_stay_out():
    for name in ("config_from_credentials", "SesameCredentials", "configFromCredentials"):
        assert not hasattr(sesamehr, name)
    assert not hasattr(SesameSDK, "from_credentials")
