import json

import httpx
import pytest

from sesamehr import SesameApiError, SesameSDK, direct_login, verify_auto_login_token
from sesamehr.auth import parse_me_profiles

# Real /api/v3/security/me shape: the user's employee identities across every
# company (favorite-ordered), flat, login email on `userEmail`, a `groupId`
# distinct from `companyId`, and a tail of non-employee entries with no company.
PROD_ME = {
    "data": [
        {
            "id": "emp-1",
            "firstName": "Ada",
            "lastName": "Lovelace",
            "userEmail": "ada@x.com",
            "companyId": "comp-1",
            "companyName": "Sesame",
            "groupId": "group-xyz",
        },
        {
            "id": "emp-2",
            "firstName": "Ada",
            "lastName": "Lovelace",
            "userEmail": "ada@x.com",
            "companyId": "comp-2",
            "companyName": "Acme",
        },
        {"id": "adviser-9", "type": "adviser"},
    ]
}

DEV_PROFILE = {
    "data": {
        "id": "emp-dev",
        "firstName": "Grace",
        "lastName": "Hopper",
        "email": "grace-notif@dev.com",
        "userEmail": "grace@dev.com",
        "companyId": "comp-dev",
        "companyName": "Dev Co",
        "groupId": "group-xyz",
    }
}


class AuthServer:
    """Serves the auth endpoints and records every request."""

    def __init__(self, me=PROD_ME, region="EU1", token="user-token"):
        self.me = me
        self.region = region
        self.token = token
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path == "/private/login-finder/v1/pre-login":
            return httpx.Response(200, json={"data": {"region": self.region}})
        if path == "/api/v3/security/login":
            return httpx.Response(200, json={"data": self.token})
        if path == "/private/external-app/v1/verify-token":
            return httpx.Response(200, json={"data": self.token})
        if path == "/api/v3/security/me":
            return httpx.Response(200, json=self.me)
        return httpx.Response(404, json={"message": f"unexpected url {request.url}"})

    @property
    def urls(self) -> list[str]:
        return [str(request.url) for request in self.requests]

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def test_production_login_uses_login_finder_then_me():
    server = AuthServer()
    result = direct_login("ada@x.com", "pw", transport=server.transport())

    assert server.urls == [
        "https://login.sesametime.com/private/login-finder/v1/pre-login",
        "https://back-eu1.sesametime.com/api/v3/security/login",
        "https://back-eu1.sesametime.com/api/v3/security/me",
    ]
    assert json.loads(server.requests[0].content) == {"email": "ada@x.com"}
    assert json.loads(server.requests[1].content) == {"email": "ada@x.com", "password": "pw"}
    me = server.requests[2]
    assert me.method == "GET"
    assert me.headers["Authorization"] == "Bearer user-token"
    # Auth flows never send tenant headers (there is no tenant yet).
    assert "CSID" not in me.headers and "ESID" not in me.headers

    assert result.region == "EU1"
    assert result.token == "user-token"
    assert result.sdk_config.environment == "production"
    assert result.employee.id == "emp-1"
    # Multi-company enumeration kept; the non-employee tail entry dropped.
    assert [e.id for e in result.employees] == ["emp-1", "emp-2"]
    # companyId comes from the flat `companyId`, never `groupId`.
    assert result.company_id == "comp-1"
    assert result.employee.email == "ada@x.com"


def test_production_login_result_shape_matches_ts():
    result = direct_login("ada@x.com", "pw", transport=AuthServer().transport())
    assert result.model_dump(mode="json", by_alias=True, exclude_unset=True) == {
        "token": "user-token",
        "region": "EU1",
        "employeeId": "emp-1",
        "companyId": "comp-1",
        "sdkConfig": {
            "token": "user-token",
            "region": "EU1",
            "companyId": "comp-1",
            "employeeId": "emp-1",
            "environment": "production",
        },
        "employee": {
            "id": "emp-1",
            "firstName": "Ada",
            "lastName": "Lovelace",
            "email": "ada@x.com",
            "companyId": "comp-1",
            "companyName": "Sesame",
        },
        "employees": [
            {
                "id": "emp-1",
                "firstName": "Ada",
                "lastName": "Lovelace",
                "email": "ada@x.com",
                "companyId": "comp-1",
                "companyName": "Sesame",
            },
            {
                "id": "emp-2",
                "firstName": "Ada",
                "lastName": "Lovelace",
                "email": "ada@x.com",
                "companyId": "comp-2",
                "companyName": "Acme",
            },
        ],
    }


def test_dev_login_skips_login_finder_and_targets_sq_server():
    server = AuthServer(me=DEV_PROFILE)
    result = direct_login("grace@dev.com", "pw", server="sq1", transport=server.transport())

    assert server.urls == [
        "https://back-sq1.sesametime.com/api/v3/security/login",
        "https://back-sq1.sesametime.com/api/v3/security/me",
    ]
    assert result.region == "SQ1"
    assert result.sdk_config.region == "SQ1"
    assert result.sdk_config.environment == "development"
    assert result.employee.model_dump() == {
        "id": "emp-dev",
        "first_name": "Grace",
        "last_name": "Hopper",
        "email": "grace@dev.com",
        "company_id": "comp-dev",
        "company_name": "Dev Co",
    }


@pytest.mark.parametrize("value", ["back-sq7", "BACK-SQ7", "Sq7"])
def test_dev_login_accepts_back_prefix_and_any_case(value):
    server = AuthServer(me=DEV_PROFILE)
    result = direct_login("g@dev.com", "pw", server=value, transport=server.transport())
    assert server.urls[0] == "https://back-sq7.sesametime.com/api/v3/security/login"
    assert result.region == "SQ7"


@pytest.mark.parametrize("value", ["eu1", "back-eu1", "sq", "sq1\n", "sq1.evil.com", "sq١"])
def test_dev_login_rejects_non_dev_servers_without_any_request(value):
    server = AuthServer()
    with pytest.raises(SesameApiError, match="expected sq1") as info:
        direct_login("x@y.com", "pw", server=value, transport=server.transport())
    assert info.value.status == 400
    assert server.requests == []


def test_empty_server_means_production():
    server = AuthServer()
    direct_login("ada@x.com", "pw", server="", transport=server.transport())
    assert server.urls[0].startswith("https://login.sesametime.com/")


def test_sdk_login_builds_client_for_the_environment():
    sdk = SesameSDK.login("ada@x.com", "pw", transport=AuthServer().transport())
    assert sdk.config.base_url == "https://back-eu1.sesametime.com"
    assert sdk.config.environment == "production"
    assert sdk.config.company_id == "comp-1"

    dev = SesameSDK.login("g@dev.com", "pw", server="back-sq3", transport=AuthServer(me=DEV_PROFILE).transport())
    assert dev.config.base_url == "https://back-sq3.sesametime.com"
    assert dev.config.environment == "development"

    sdk2, details = SesameSDK.login_with_details("g@dev.com", "pw", server="sq2", transport=AuthServer(me=DEV_PROFILE).transport())
    assert sdk2.config.region == "SQ2"
    assert details.employee_id == "emp-dev"


def test_login_invalid_credentials():
    server = AuthServer(token=None)
    with pytest.raises(SesameApiError) as info:
        direct_login("ada@x.com", "wrong", transport=server.transport())
    assert info.value.status == 401
    assert info.value.message == "Invalid credentials"


def test_login_unknown_region():
    server = AuthServer(region=None)
    with pytest.raises(SesameApiError) as info:
        direct_login("nobody@x.com", "pw", transport=server.transport())
    assert info.value.status == 400
    assert info.value.message == "Could not determine region for this email"


def test_login_without_employee_identities():
    # Only non-employee entries (no companyId): nothing to log in as.
    server = AuthServer(me={"data": [{"id": "adviser-9", "type": "adviser"}]})
    with pytest.raises(SesameApiError) as info:
        direct_login("ada@x.com", "pw", transport=server.transport())
    assert info.value.status == 500
    assert info.value.message == "Could not retrieve employee details"


def test_parse_me_flat_shape():
    [profile] = parse_me_profiles(
        {
            "data": {
                "id": "e1",
                "firstName": "Grace",
                "lastName": "Hopper",
                "email": "notif@x.com",
                "userEmail": "login@x.com",
                "companyId": "comp-1",
                "companyName": "Sesame",
                "groupId": "group-1",
                "imageProfileURL": "https://cdn/x.jpg",
            }
        }
    )
    assert profile.model_dump(by_alias=True) == {
        "id": "e1",
        "firstName": "Grace",
        "lastName": "Hopper",
        "email": "login@x.com",
        "companyId": "comp-1",
        "companyName": "Sesame",
        "imageProfileURL": "https://cdn/x.jpg",
    }


def test_parse_me_nested_legacy_shape():
    [profile] = parse_me_profiles(
        {
            "data": [
                {
                    "employee": {
                        "id": "emp-1",
                        "fullName": {"firstName": "Ada", "lastName": "Lovelace"},
                        "email": {"value": "ada@x.com"},
                        "companyView": {"id": "comp-1", "name": "Sesame"},
                    }
                }
            ]
        }
    )
    assert (profile.id, profile.first_name, profile.last_name) == ("emp-1", "Ada", "Lovelace")
    assert (profile.email, profile.company_id, profile.company_name) == ("ada@x.com", "comp-1", "Sesame")
    assert profile.image_profile_url is None


def test_parse_me_drops_entries_without_id():
    parsed = parse_me_profiles({"data": [{"id": "emp-1", "companyId": "c1"}, {"type": "adviser"}, {"firstName": "x"}, None, "x"]})
    assert [p.id for p in parsed] == ["emp-1"]


def test_parse_me_group_id_is_last_resort():
    [profile] = parse_me_profiles({"data": {"id": "e1", "groupId": "grp-only"}})
    assert profile.company_id == "grp-only"


def test_parse_me_fallbacks_are_null_coalescing():
    # `??` semantics: an empty string is a value, only null/missing falls back.
    [profile] = parse_me_profiles(
        {"data": {"id": "e1", "companyId": "", "groupId": "grp", "firstName": None, "fullName": {"firstName": "Ada"}, "userEmail": "", "email": "n@x.com"}}
    )
    assert profile.company_id == ""
    assert profile.first_name == "Ada"
    assert profile.email == ""


def test_parse_me_nested_employee_without_id_does_not_fall_back_to_record():
    assert parse_me_profiles({"data": {"id": "outer", "employee": {"fullName": {}}}}) == []


def test_parse_me_missing_data():
    assert parse_me_profiles({}) == []
    assert parse_me_profiles({"data": None}) == []
    assert parse_me_profiles(None) == []


def test_auto_login_preserves_mobile_region():
    server = AuthServer(
        me={
            "data": [
                {
                    "id": "emp-1",
                    "userId": "account-1",
                    "firstName": "Ana",
                    "lastName": "García",
                    "email": "ana@company.com",
                    "groupId": "company-1",
                    "imageProfileURL": None,
                }
            ]
        }
    )
    result = verify_auto_login_token("single-use", "back-mobile-eu1", transport=server.transport())

    assert server.urls == [
        "https://back-mobile-eu1.sesametime.com/private/external-app/v1/verify-token",
        "https://back-mobile-eu1.sesametime.com/api/v3/security/me",
    ]
    assert json.loads(server.requests[0].content) == {"token": "single-use"}
    assert server.requests[1].headers["Authorization"] == "Bearer user-token"
    assert result.token == "user-token"
    assert result.region == "MOBILE-EU1"
    # prefers `id` (employee id) over `userId` (account id)
    assert result.employee_id == "emp-1"
    # no companyId on this backend: groupId is the fallback
    assert result.company_id == "company-1"
    assert result.profile.first_name == "Ana"


def test_auto_login_uses_shared_me_parser():
    result = verify_auto_login_token("tok", "back-eu1", transport=AuthServer().transport())
    assert result.model_dump(mode="json", by_alias=True, exclude_unset=True) == {
        "token": "user-token",
        "region": "EU1",
        "employeeId": "emp-1",
        "companyId": "comp-1",
        # No explicit environment: resolve_config derives it from the region.
        "sdkConfig": {"token": "user-token", "region": "EU1", "companyId": "comp-1", "employeeId": "emp-1"},
        "profile": {
            "id": "emp-1",
            "firstName": "Ada",
            "lastName": "Lovelace",
            "email": "ada@x.com",
            "companyId": "comp-1",
            "imageProfileURL": None,
        },
    }


def test_auto_login_on_dev_server_resolves_to_development():
    sdk = SesameSDK.auto_login("tok", "back-sq4", transport=AuthServer(me=DEV_PROFILE).transport())
    assert sdk.config.region == "SQ4"
    assert sdk.config.environment == "development"
    assert sdk.config.base_url == "https://back-sq4.sesametime.com"


def test_auto_login_takes_first_profile_even_without_company():
    # Unlike login, auto-login does not filter entries without a company.
    server = AuthServer(me={"data": [{"id": "adviser-9", "type": "adviser"}]})
    result = verify_auto_login_token("tok", "back-eu1", transport=server.transport())
    assert result.employee_id == "adviser-9"
    assert result.company_id == ""


def test_auto_login_failed_verification():
    server = AuthServer(token="")
    with pytest.raises(SesameApiError) as info:
        verify_auto_login_token("tok", "back-eu1", transport=server.transport())
    assert info.value.status == 401
    assert info.value.message == "Token verification failed"


def test_auto_login_without_profile():
    server = AuthServer(me={"data": []})
    with pytest.raises(SesameApiError) as info:
        verify_auto_login_token("tok", "back-eu1", transport=server.transport())
    assert info.value.status == 500
    assert info.value.message == "Could not retrieve employee profile"


@pytest.mark.parametrize("region", ["evil.example.com/path", "back-eu1\n", "back eu1", ""])
def test_auto_login_rejects_bad_subdomain(region):
    server = AuthServer()
    with pytest.raises(SesameApiError) as info:
        verify_auto_login_token("tok", region, transport=server.transport())
    assert info.value.status == 400
    assert server.requests == []
