import re
from typing import Any

import httpx
from pydantic import Field

from ._base import SesameModel
from ._fetch import do_fetch, validate_subdomain
from .config import SesameConfig, SesameEnvironment
from .errors import SesameApiError

LOGIN_FINDER_URL = "https://login.sesametime.com"
_PRE_LOGIN_ENDPOINT = "/private/login-finder/v1/pre-login"
_LOGIN_ENDPOINT = "/api/v3/security/login"
# The single profile endpoint used by every auth flow (production login, dev
# login, and auto-login). `/me` returns the user's employee identities across
# all their companies (favorite-ordered), plus a tail of non-employee entries
# (adviser / reseller / auditPortal) that carry no `companyId`. `/me-oauth`
# returns the same list but does not exist on the dev servers (back-sqN), so
# `/me` is the one path that works everywhere.
_ME_ENDPOINT = "/api/v3/security/me"

# Dev servers are sq1..sq13; like TS, any `sq<digits>` is accepted.
_DEV_SERVER = re.compile(r"sq[0-9]+", re.ASCII)
_BACK_PREFIX = re.compile(r"^back-", re.IGNORECASE | re.ASCII)


class EmployeeEntry(SesameModel):
    id: str
    first_name: str = ""
    last_name: str = ""
    email: str = ""
    company_id: str = ""
    company_name: str = ""


class LoginResult(SesameModel):
    token: str
    region: str
    employee_id: str
    """Default (first) employee ID."""
    company_id: str
    """Default (first) company ID."""
    sdk_config: SesameConfig
    """SDK config for the default employee — pass to `SesameSDK(...)`."""
    employee: EmployeeEntry
    """Default (first) employee details."""
    employees: list[EmployeeEntry] = Field(default_factory=list)
    """All employees/companies the user belongs to. More than one means multi-company."""


class MeProfileRecord(SesameModel):
    """Internal: one employee identity parsed from an `/api/v3/security/me`
    record, normalized to one flat shape whatever the backend's serialization.
    Both the login and auto-login flows derive their public result from it."""

    id: str
    first_name: str = ""
    last_name: str = ""
    email: str = ""
    company_id: str = ""
    company_name: str = ""
    image_profile_url: str | None = Field(None, alias="imageProfileURL")


def direct_login(
    email: str,
    password: str,
    *,
    server: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> LoginResult:
    """Direct login against the Sesame API.
    Same flow the SSO uses internally - no OAuth, no redirects.

    1. POST login-finder -> get region
    2. POST /api/v3/security/login -> get token
    3. GET /api/v3/security/me -> get employee details

    `server` is **development only**: the dev server to log in against,
    `"sq1"` … `"sq13"` (a leading `back-` is accepted too). When set, the
    production login-finder is skipped and login goes directly to
    `https://back-<server>.sesametime.com`, and the resulting config is marked
    `environment="development"`. Omit it for production.
    """
    # Development: the server is pre-selected, so skip the login-finder.
    if server:
        return _dev_login(server, email, password, transport)

    region = _find_region(email, transport)

    subdomain = f"back-{region.lower()}"
    validate_subdomain(subdomain)
    base_url = f"https://{subdomain}.sesametime.com"
    token = _perform_login(base_url, email, password, transport)

    employees = _get_employees(base_url, token, transport)
    return _login_result(token, region, employees, "production")


def _dev_login(server: str, email: str, password: str, transport: httpx.BaseTransport | None) -> LoginResult:
    """No login-finder exists in dev: log in directly against the chosen
    back-sqN server with the same login and `/me` endpoints as production."""
    bare = _BACK_PREFIX.sub("", server).lower()  # "back-sq1" | "sq1" -> "sq1"
    # Reject anything else so we never log into a production datacenter while
    # stamping the session as `development`.
    if not _DEV_SERVER.fullmatch(bare):
        raise SesameApiError(400, {"message": f'Invalid dev server "{server}" — expected sq1..sq13.'})
    subdomain = f"back-{bare}"
    validate_subdomain(subdomain)
    base_url = f"https://{subdomain}.sesametime.com"
    region = bare.upper()  # "SQ1": resolve_config rebuilds back-sq1

    token = _perform_login(base_url, email, password, transport)
    employees = _get_employees(base_url, token, transport)
    return _login_result(token, region, employees, "development")


def _login_result(
    token: str, region: str, employees: list[EmployeeEntry], environment: SesameEnvironment
) -> LoginResult:
    employee = employees[0]
    sdk_config = SesameConfig(
        token=token,
        region=region,
        company_id=employee.company_id,
        employee_id=employee.id,
        environment=environment,
    )
    return LoginResult(
        token=token,
        region=region,
        employee_id=employee.id,
        company_id=employee.company_id,
        sdk_config=sdk_config,
        employee=employee,
        employees=employees,
    )


def _find_region(email: str, transport: httpx.BaseTransport | None) -> str:
    body = do_fetch(
        f"{LOGIN_FINDER_URL}{_PRE_LOGIN_ENDPOINT}",
        method="POST",
        json_body={"email": email},
        transport=transport,
    )
    data = body.get("data") if isinstance(body, dict) else None
    region = data.get("region") if isinstance(data, dict) else None
    if not region:
        raise SesameApiError(400, {"message": "Could not determine region for this email"})
    return region


def _perform_login(base_url: str, email: str, password: str, transport: httpx.BaseTransport | None) -> str:
    body = do_fetch(
        f"{base_url}{_LOGIN_ENDPOINT}",
        method="POST",
        json_body={"email": email, "password": password},
        transport=transport,
    )
    token = body.get("data") if isinstance(body, dict) else None
    if not token:
        raise SesameApiError(401, {"message": "Invalid credentials"})
    return token


def _get_employees(base_url: str, token: str, transport: httpx.BaseTransport | None) -> list[EmployeeEntry]:
    body = do_fetch(
        f"{base_url}{_ME_ENDPOINT}",
        method="GET",
        headers={"Authorization": f"Bearer {token}"},
        transport=transport,
    )

    # `/me` lists every company the user belongs to, then appends non-employee
    # entries (adviser/reseller/auditPortal) with no `companyId`: keep only the
    # real employee identities.
    employees = [
        EmployeeEntry(
            id=profile.id,
            first_name=profile.first_name,
            last_name=profile.last_name,
            email=profile.email,
            company_id=profile.company_id,
            company_name=profile.company_name,
        )
        for profile in parse_me_profiles(body)
        if profile.company_id
    ]

    if not employees:
        raise SesameApiError(500, {"message": "Could not retrieve employee details"})

    return employees


def parse_me_profiles(body: Any) -> list[MeProfileRecord]:
    """Internal: parse an `/api/v3/security/me` response body (`{"data": ...}`)
    into the employee identities it carries. Accepts both the single-object and
    the list `data` shapes, and drops the entries that are not employees."""
    raw = body.get("data") if isinstance(body, dict) else None
    records = raw if isinstance(raw, list) else [raw]
    profiles = (_normalize_me_record(record) for record in records)
    return [profile for profile in profiles if profile is not None]


def _normalize_me_record(record: Any) -> MeProfileRecord | None:
    """Normalize one raw `/me` (or legacy `me-oauth`) record, or None when it
    is not an employee identity (no `id`), e.g. the adviser/reseller/auditPortal
    entries `/me` appends.

    Handles both serializations the backend can emit:
      - flat (`/me`, EmployeeMeView): `{id, firstName, lastName, userEmail,
        companyId, companyName, groupId, imageProfileURL}`
      - nested (`me-oauth`, EmployeeForMeOauthView): `{employee: {id,
        fullName: {firstName, lastName}, email: {value}, companyView: {id, name}}}`

    Fallbacks follow the TS `??` chain: only a missing/null value falls through,
    an empty string is kept.
    """
    # `me-oauth` nests the employee under `employee`; `/me` is already flat.
    nested = record.get("employee") if isinstance(record, dict) else None
    emp = nested if nested is not None else record
    # Always prefer the employee `id` over `userId` (the mobile shape also
    # exposes the account `userId`, which /api/v3/employees/{id}/* rejects).
    if not isinstance(emp, dict) or not emp.get("id"):
        return None

    full_name = _as_dict(emp.get("fullName"))
    company = _as_dict(emp.get("companyView"))
    # `/me` carries the login email on `userEmail` (`email` is the notification
    # email); `me-oauth` nests it as `email.value`.
    email_field = _coalesce(emp.get("userEmail"), emp.get("email"))
    email = email_field if isinstance(email_field, str) else _coalesce(_as_dict(email_field).get("value"), "")

    return MeProfileRecord(
        id=emp["id"],
        first_name=_coalesce(emp.get("firstName"), full_name.get("firstName"), ""),
        last_name=_coalesce(emp.get("lastName"), full_name.get("lastName"), ""),
        email=email,
        # `/me` returns the company on `companyId` AND a distinct `groupId` (the
        # group, null unless the company belongs to one). Prefer `companyId`;
        # `me-oauth` nests it as `companyView.id`; `groupId` is a last resort
        # for backends that expose the company there.
        company_id=_coalesce(emp.get("companyId"), company.get("id"), emp.get("groupId"), ""),
        company_name=_coalesce(emp.get("companyName"), company.get("name"), ""),
        image_profile_url=emp.get("imageProfileURL"),
    )


def _coalesce(*values: Any) -> Any:
    """The JS `??` chain: the first value that is not None."""
    for value in values:
        if value is not None:
            return value
    return None


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}
