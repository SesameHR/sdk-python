from sesamehr import SesameConfig, resolve_config
from sesamehr.config import tenant_headers


def test_resolve_defaults():
    resolved = resolve_config(
        SesameConfig(token="t", region="EU1", company_id="c", employee_id="e")
    )
    assert resolved.base_url == "https://back-eu1.sesametime.com"
    assert resolved.bi_base_url == "https://gateway.sesametime.com"
    assert resolved.timeout == 30.0


def test_resolve_respects_overrides():
    resolved = resolve_config(
        SesameConfig(
            token="t",
            region="MX1",
            company_id="c",
            employee_id="e",
            base_url="https://custom.example.com",
            bi_base_url="https://bi.example.com",
            timeout=5,
        )
    )
    assert resolved.base_url == "https://custom.example.com"
    assert resolved.bi_base_url == "https://bi.example.com"
    assert resolved.timeout == 5.0


def test_resolve_preserves_mobile_region():
    resolved = resolve_config(
        SesameConfig(token="t", region="MOBILE-EU1", company_id="c", employee_id="e")
    )
    assert resolved.base_url == "https://back-mobile-eu1.sesametime.com"


def test_config_accepts_camel_case_aliases():
    config = SesameConfig(token="t", region="EU1", companyId="c", employeeId="e")
    assert config.company_id == "c"
    assert config.employee_id == "e"


def test_tenant_headers():
    resolved = resolve_config(
        SesameConfig(token="t", region="EU1", company_id="c-1", employee_id="e-1")
    )
    assert tenant_headers(resolved) == {"CSID": "c-1", "ESID": "e-1"}


def test_tenant_headers_skips_empty():
    resolved = resolve_config(
        SesameConfig(token="t", region="EU1", company_id="", employee_id="e-1")
    )
    assert tenant_headers(resolved) == {"ESID": "e-1"}


def _resolve(**overrides):
    config = {"token": "t", "region": "EU1", "company_id": "c", "employee_id": "e", **overrides}
    return resolve_config(SesameConfig(**config))


def test_environment_defaults_to_production():
    assert _resolve().environment == "production"


def test_explicit_development_environment():
    resolved = _resolve(region="SQ1", environment="development")
    assert resolved.environment == "development"
    assert resolved.base_url == "https://back-sq1.sesametime.com"


def test_sq_region_auto_detects_development():
    for region in ["SQ1", "sq7", "SQ13", "sq99"]:
        assert _resolve(region=region).environment == "development"
    for region in ["EU1", "MOBILE-EU1", "SQ", "SQ1X", "back-sq1", "SQ١"]:
        assert _resolve(region=region).environment == "production"


def test_explicit_environment_always_wins():
    assert _resolve(region="SQ1", environment="production").environment == "production"
    assert _resolve(region="EU1", environment="development").environment == "development"


def test_unknown_environment_is_rejected():
    import pydantic
    import pytest

    with pytest.raises(pydantic.ValidationError):
        SesameConfig(token="t", region="EU1", company_id="c", employee_id="e", environment="staging")


def test_empty_overrides_are_kept_like_ts_nullish_coalescing():
    # TS resolves with `??`: only a missing option falls back to the default.
    resolved = _resolve(base_url="", bi_base_url="", timeout=0)
    assert resolved.base_url == ""
    assert resolved.bi_base_url == ""
    assert resolved.timeout == 0


def test_default_bi_base_url_constant():
    from sesamehr.config import DEFAULT_BI_BASE_URL

    assert DEFAULT_BI_BASE_URL == "https://gateway.sesametime.com"
    assert _resolve().bi_base_url == DEFAULT_BI_BASE_URL
