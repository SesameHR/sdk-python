import re

import httpx
from pydantic import Field

from ._base import SesameModel
from ._fetch import do_fetch, validate_subdomain
from .auth import parse_me_profiles
from .config import SesameConfig
from .errors import SesameApiError

_VERIFY_TOKEN_ENDPOINT = "/private/external-app/v1/verify-token"
_ME_ENDPOINT = "/api/v3/security/me"


class AutoLoginProfile(SesameModel):
    id: str
    first_name: str = ""
    last_name: str = ""
    email: str = ""
    company_id: str = ""
    image_profile_url: str | None = Field(None, alias="imageProfileURL")


class AutoLoginResult(SesameModel):
    token: str
    region: str
    employee_id: str
    company_id: str
    sdk_config: SesameConfig
    profile: AutoLoginProfile


def verify_auto_login_token(
    token: str,
    region: str,
    *,
    transport: httpx.BaseTransport | None = None,
) -> AutoLoginResult:
    """Verify an auto-login token from an external Sesame redirect.

    Flow (mirrors sesame-kitchen SesameAuthController::autoLogin):
    1. POST /private/external-app/v1/verify-token -> user token
    2. GET /api/v3/security/me -> employee profile

    `region` is the full subdomain (e.g. "back-eu1", "back-mx1",
    "back-mobile-eu1", ...) — whatever the redirect URL passes as
    `sesameRegion` (lowercased). NOT the region code.
    """
    validate_subdomain(region)

    base_url = f"https://{region}.sesametime.com"

    user_token = _exchange_token(base_url, token, transport)
    profile = _get_profile(base_url, user_token, transport)

    # Extract the region code from the subdomain by stripping only the `back-`
    # prefix. Datacenter-agnostic: "back-eu1" -> "EU1", "back-mobile-eu1" ->
    # "MOBILE-EU1". The `mobile-` segment is preserved so resolve_config()
    # reconstructs the correct subdomain (back-mobile-<id>).
    region_code = re.sub(r"^back-", "", region, flags=re.IGNORECASE).upper()

    sdk_config = SesameConfig(
        token=user_token,
        region=region_code,
        company_id=profile.company_id,
        employee_id=profile.id,
    )

    return AutoLoginResult(
        token=user_token,
        region=region_code,
        employee_id=profile.id,
        company_id=profile.company_id,
        sdk_config=sdk_config,
        profile=profile,
    )


def _exchange_token(base_url: str, token: str, transport: httpx.BaseTransport | None) -> str:
    body = do_fetch(
        f"{base_url}{_VERIFY_TOKEN_ENDPOINT}",
        method="POST",
        json_body={"token": token},
        transport=transport,
    )
    user_token = body.get("data") if isinstance(body, dict) else None
    if not user_token:
        raise SesameApiError(401, {"message": "Token verification failed"})
    return user_token


def _get_profile(base_url: str, user_token: str, transport: httpx.BaseTransport | None) -> AutoLoginProfile:
    body = do_fetch(
        f"{base_url}{_ME_ENDPOINT}",
        method="GET",
        headers={"Authorization": f"Bearer {user_token}"},
        transport=transport,
    )

    # Shared `/me` parser (the one the login flow uses): handles the
    # single-object `{data: {...}}` and list `{data: [{...}]}` shapes, prefers
    # the employee `id` over the account `userId`, and takes the company from
    # `companyId` (falling back to `groupId`). The first entry is the favorite
    # employee; unlike login, entries without a company are not filtered out.
    profiles = parse_me_profiles(body)
    if not profiles:
        raise SesameApiError(500, {"message": "Could not retrieve employee profile"})
    profile = profiles[0]

    return AutoLoginProfile(
        id=profile.id,
        first_name=profile.first_name,
        last_name=profile.last_name,
        email=profile.email,
        company_id=profile.company_id,
        image_profile_url=profile.image_profile_url,
    )
