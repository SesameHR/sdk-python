import re
from typing import Literal

from ._base import SesameModel

SesameEnvironment = Literal["production", "development"]
"""Which Sesame environment the SDK targets.

- `production` (default): the normal `back-<region>.sesametime.com` datacenters.
- `development`: the internal dev servers `back-sq1` … `back-sq13`. REST works
  the same, but BI/analytics is NOT available there: BiClient raises in this
  mode instead of querying production (unless `bi_base_url` points at a dev
  gateway such as `gateway-sqx`).
"""

DEFAULT_BI_BASE_URL = "https://gateway.sesametime.com"
"""Production BI gateway. BI stays blocked in development while `bi_base_url` points here."""

# A `sqN` region is an internal dev server (back-sq1..back-sq13). ASCII-only
# matching, like the JS `/^sq\d+$/i` (Python's Unicode mode would also accept
# non-ASCII digits and case-fold "ſ" to "s").
_DEV_REGION = re.compile(r"sq[0-9]+", re.IGNORECASE | re.ASCII)


class SesameConfig(SesameModel):
    """SDK credentials and connection options.

    `timeout` is in seconds (the TypeScript SDK uses milliseconds).
    """

    token: str
    region: str
    company_id: str
    employee_id: str
    environment: SesameEnvironment | None = None
    base_url: str | None = None
    bi_base_url: str | None = None
    timeout: float | None = None


class ResolvedConfig(SesameModel):
    token: str
    region: str
    company_id: str
    employee_id: str
    environment: SesameEnvironment
    base_url: str
    bi_base_url: str
    timeout: float


def tenant_headers(config: ResolvedConfig) -> dict[str, str]:
    """Tenant context headers the Sesame API uses to resolve "which entity is
    acting": CSID (company) + ESID (employee). The native Sesame app sends them
    on every call; without them a multi-company user's token silently resolves
    to its default employee/company, ignoring the company_id/employee_id the
    SDK was configured with (REST reads act as the wrong employee and BI
    queries return the default company's data).
    """
    headers: dict[str, str] = {}
    if config.company_id:
        headers["CSID"] = config.company_id
    if config.employee_id:
        headers["ESID"] = config.employee_id
    return headers


def resolve_config(config: SesameConfig) -> ResolvedConfig:
    # Unset options fall back with `is None` checks, like the TS `??`: an
    # explicit empty string is kept, not replaced by the default.
    return ResolvedConfig(
        token=config.token,
        region=config.region,
        company_id=config.company_id,
        employee_id=config.employee_id,
        # A `sqN` region defaults to development even when the caller didn't
        # say so, which keeps BI guarded however the config was built (login,
        # auto-login, manual). An explicit `environment` always wins.
        environment=config.environment
        if config.environment is not None
        else ("development" if _DEV_REGION.fullmatch(config.region) else "production"),
        base_url=config.base_url
        if config.base_url is not None
        else f"https://back-{config.region.lower()}.sesametime.com",
        bi_base_url=config.bi_base_url if config.bi_base_url is not None else DEFAULT_BI_BASE_URL,
        timeout=config.timeout if config.timeout is not None else 30.0,
    )
