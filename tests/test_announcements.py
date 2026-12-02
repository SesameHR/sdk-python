import json

import httpx
from conftest import Recorder, make_sdk

BASE = "/private/notification/v1"
AUDIENCE = f"{BASE}/companies/company-1/entity-announcement/announcements/ann-1"
EMAIL_PATH = "/api/v3/companies/company-1/configurations/announcement-send-by-email"
PAGE = {"data": [{"id": "a-1", "title": "News"}], "meta": {"total": 1, "page": 1, "lastPage": 1, "perPage": 20}}


def body(recorder):
    return json.loads(recorder.last.content) if recorder.last.content else None


def query(recorder):
    return sorted(recorder.last.url.params.multi_items())


# --- Employee-facing ---


def test_list_applies_the_newest_first_non_archived_defaults():
    recorder = Recorder({"data": [{"id": "a-1", "title": "News", "iReadIt": False}]})
    sdk = make_sdk(recorder)

    announcements = sdk.announcements.list()

    assert recorder.last.url.path == f"{BASE}/employee-announcements"
    assert query(recorder) == [("archivedAt[null]", "true"), ("limit", "20"), ("orderBy", "sentAt desc")]
    assert announcements[0].i_read_it is False


def test_list_honors_limit():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.announcements.list(limit=5)

    assert recorder.last.url.params["limit"] == "5"


def test_list_small_calls_the_compact_app_endpoint():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.announcements.list_small()

    assert recorder.last.url.path == f"{BASE}/employee-announcements-small"
    assert query(recorder) == [("archivedAt[null]", "true"), ("limit", "20"), ("orderBy", "sentAt desc")]


def test_detail_fetches_by_id():
    recorder = Recorder({"data": {"id": "ann-1", "title": "T"}})
    sdk = make_sdk(recorder)

    announcement = sdk.announcements.detail("ann-1")

    assert recorder.last.url.path == f"{BASE}/announcements/ann-1"
    assert announcement.title == "T"


def test_mark_as_read_posts_without_body():
    recorder = Recorder(lambda request: httpx.Response(204))
    sdk = make_sdk(recorder)

    sdk.announcements.mark_as_read("ann-1")

    assert recorder.last.method == "POST"
    assert recorder.last.url.path == f"{BASE}/announcements/ann-1/read"
    assert recorder.last.content == b""
    assert "Content-Type" not in recorder.last.headers


def test_deprecated_email_config_delegates_to_admin():
    recorder = Recorder({"data": {"enabled": True}})
    sdk = make_sdk(recorder)

    assert sdk.announcements.get_email_config() == {"enabled": True}
    assert recorder.last.url.path == EMAIL_PATH

    sdk.announcements.set_email_config(enabled=True, subject="Hi")
    assert recorder.last.method == "PUT"
    assert recorder.last.url.path == EMAIL_PATH
    assert body(recorder) == {"enabled": True, "subject": "Hi"}


# --- Admin: authoring ---


def test_admin_create_posts_the_announcement_body():
    recorder = Recorder({"data": {"id": "ann-1"}})
    sdk = make_sdk(recorder)

    created = sdk.announcements.admin.create(sender_id="emp-1", status="draft", title="Hi", employee_ids=["e1"])

    assert recorder.last.method == "POST"
    assert recorder.last.url.path == f"{BASE}/announcements"
    assert body(recorder) == {"senderId": "emp-1", "status": "draft", "title": "Hi", "employeeIds": ["e1"]}
    assert created.id == "ann-1"


def test_admin_update_puts_to_the_announcement_id():
    recorder = Recorder({"data": {"id": "ann-1"}})
    sdk = make_sdk(recorder)

    sdk.announcements.admin.update("ann-1", status="published", title="T", message="M", all_company=True)

    assert recorder.last.method == "PUT"
    assert recorder.last.url.path == f"{BASE}/announcements/ann-1"
    assert body(recorder) == {"status": "published", "title": "T", "message": "M", "allCompany": True}


def test_admin_delete_and_delete_image_send_no_body():
    recorder = Recorder(lambda request: httpx.Response(204))
    sdk = make_sdk(recorder)

    sdk.announcements.admin.delete("ann-1")
    assert (recorder.last.method, recorder.last.url.path) == ("DELETE", f"{BASE}/announcements/ann-1")
    assert recorder.last.content == b""

    sdk.announcements.admin.delete_image("ann-1")
    assert (recorder.last.method, recorder.last.url.path) == ("DELETE", f"{BASE}/announcements/ann-1/image")


def test_admin_bulk_actions_send_the_ids():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)
    admin = sdk.announcements.admin

    admin.bulk_delete(["a", "b"])
    assert (recorder.last.method, recorder.last.url.path) == ("DELETE", f"{BASE}/announcements/bulk-delete")
    assert body(recorder) == {"announcementIds": ["a", "b"]}

    for name, path in [("duplicate", "duplicate"), ("archive", "archive"), ("unarchive", "unarchive")]:
        getattr(admin, name)(["a"])
        assert (recorder.last.method, recorder.last.url.path) == ("POST", f"{BASE}/announcements/{path}")
        assert body(recorder) == {"announcementIds": ["a"]}


def test_admin_upload_image_sends_multipart_with_the_image_field():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    sdk.announcements.admin.upload_image("ann-1", b"x", "pic.png")

    assert recorder.last.url.path == f"{BASE}/announcements/ann-1/image"
    assert recorder.last.headers["Content-Type"].startswith("multipart/form-data")
    assert b'name="image"; filename="pic.png"' in recorder.last.content


# --- Admin: listings and analytics ---


def test_admin_list_gets_the_paginated_admin_list():
    recorder = Recorder(PAGE)
    sdk = make_sdk(recorder)

    page = sdk.announcements.admin.list(page=2, search="q", order_by="sentAt desc")

    assert recorder.last.url.path == f"{BASE}/announcements"
    assert query(recorder) == [("limit", "20"), ("orderBy", "sentAt desc"), ("page", "2"), ("search", "q")]
    assert page.data[0].title == "News"


def test_admin_group_listings():
    recorder = Recorder(PAGE)
    sdk = make_sdk(recorder)

    sdk.announcements.admin.list_all_group(search="x")
    assert recorder.last.url.path == f"{BASE}/announcements-all-group"
    assert query(recorder) == [("limit", "20"), ("page", "1"), ("search", "x")]

    sdk.announcements.admin.list_all_group_dashboard(limit=5)
    assert recorder.last.url.path == f"{BASE}/announcements-all-group-dashboard"
    assert query(recorder) == [("limit", "5"), ("page", "1")]


def test_admin_viewers_gets_the_paginated_viewers():
    recorder = Recorder({"data": [{"employeeId": "e1"}], "meta": {"total": 1}})
    sdk = make_sdk(recorder)

    page = sdk.announcements.admin.viewers("ann-1")

    assert recorder.last.url.path == f"{BASE}/announcements/ann-1/viewers"
    assert query(recorder) == [("limit", "20"), ("page", "1")]
    assert page.data == [{"employeeId": "e1"}]


def test_admin_status_listings_share_the_paging_shape():
    recorder = Recorder(PAGE)
    sdk = make_sdk(recorder)
    admin = sdk.announcements.admin

    for name, suffix in [
        ("receivers", "receivers"),
        ("read_status", "employee-read-status"),
        ("unread_status", "employee-unread-status"),
        ("react_status", "employee-react-status"),
        ("not_react_status", "employee-not-react-status"),
    ]:
        getattr(admin, name)("ann-1", search="ana")
        assert recorder.last.url.path == f"{BASE}/announcements/ann-1/{suffix}"
        assert query(recorder) == [("limit", "20"), ("page", "1"), ("search", "ana")]


def test_admin_analytics_unwrap_data():
    recorder = Recorder({"data": {"web": 3}})
    sdk = make_sdk(recorder)
    admin = sdk.announcements.admin

    for name, suffix in [
        ("device_analytics", "device-analytics"),
        ("reach_analytics", "reach-analytics"),
        ("traffic_analytics", "traffic-analytics"),
    ]:
        assert getattr(admin, name)("ann-1") == {"web": 3}
        assert recorder.last.url.path == f"{BASE}/announcements/ann-1/{suffix}"


# --- Admin: audience ---


def test_admin_assigned_and_not_assigned_routes():
    recorder = Recorder(PAGE)
    sdk = make_sdk(recorder)

    sdk.announcements.admin.assigned("ann-1", "all")
    assert recorder.last.url.path == f"{AUDIENCE}/assigned-all"

    sdk.announcements.admin.not_assigned("ann-1", "office", page=3)
    assert recorder.last.url.path == f"{AUDIENCE}/not-assigned-office"
    assert query(recorder) == [("limit", "20"), ("page", "3")]


def test_admin_assign_posts_entity_reference_id_to_the_audience_route():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    sdk.announcements.admin.assign("ann-1", "employee", "emp-9")

    assert (recorder.last.method, recorder.last.url.path) == ("POST", f"{AUDIENCE}/employee")
    assert body(recorder) == {"entityReferenceId": "emp-9"}


def test_admin_unassign_deletes_entity_reference_id_from_the_audience_route():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    sdk.announcements.admin.unassign("ann-1", "department", "dep-3")

    assert (recorder.last.method, recorder.last.url.path) == ("DELETE", f"{AUDIENCE}/department")
    assert body(recorder) == {"entityReferenceId": "dep-3"}


def test_admin_assign_all_sends_only_given_filters():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    sdk.announcements.admin.assign_all("ann-1", "employee")
    assert recorder.last.url.path == f"{AUDIENCE}/assign/all-employee"
    assert body(recorder) == {}

    sdk.announcements.admin.assign_all("ann-1", "employee", office_ids=["o1"], not_assigned=["e2"], search="a")
    assert body(recorder) == {"officeIds": ["o1"], "notAssigned": ["e2"], "search": "a"}


def test_admin_total_assigned_and_bulk_unassign():
    recorder = Recorder({"data": 4})
    sdk = make_sdk(recorder)

    assert sdk.announcements.admin.total_assigned("ann-1") == 4
    assert recorder.last.url.path == f"{AUDIENCE}/total-assigned"

    sdk.announcements.admin.bulk_unassign("ann-1", "office")
    assert (recorder.last.method, recorder.last.url.path) == (
        "DELETE",
        f"{BASE}/companies/company-1/entity-announcement/announcements/bulk/ann-1/office",
    )
    assert recorder.last.content == b""


# --- Admin: targeting and config ---


def test_admin_targeting_listings():
    recorder = Recorder(PAGE)
    sdk = make_sdk(recorder)
    admin = sdk.announcements.admin

    admin.departments()
    assert recorder.last.url.path == f"{BASE}/companies/company-1/announcements/departments"
    admin.offices(search="mad")
    assert recorder.last.url.path == f"{BASE}/companies/company-1/announcements/offices"
    assert query(recorder) == [("limit", "20"), ("page", "1"), ("search", "mad")]
    admin.group_companies("grp-1")
    assert recorder.last.url.path == f"{BASE}/groups/grp-1/companies"


def test_admin_companies_details_passes_company_ids_as_an_array_query():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    sdk.announcements.admin.companies_details(["c1", "c2"])

    assert recorder.last.url.path == f"{BASE}/announcements/companies/details"
    assert recorder.last.url.params.multi_items() == [("companyIds[]", "c1"), ("companyIds[]", "c2")]


def test_admin_show_viewers_config():
    recorder = Recorder({"data": {"enabled": False}})
    sdk = make_sdk(recorder)
    path = f"{BASE}/companies/company-1/configurations/show-viewers-announcement"

    assert sdk.announcements.admin.get_show_viewers() == {"enabled": False}
    assert recorder.last.url.path == path

    sdk.announcements.admin.set_show_viewers(True)
    assert (recorder.last.method, recorder.last.url.path) == ("PUT", path)
    assert body(recorder) == {"enabled": True}


def test_admin_email_config_uses_the_v3_core_context_base():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    sdk.announcements.admin.get_email_config()
    assert recorder.last.url.path == EMAIL_PATH

    sdk.announcements.admin.set_email_config(enabled=False, company_logo_source="custom", company_logo_size_px=40)
    assert (recorder.last.method, recorder.last.url.path) == ("PUT", EMAIL_PATH)
    assert body(recorder) == {"enabled": False, "companyLogoSource": "custom", "companyLogoSizePx": 40}


def test_admin_upload_image_names_raw_bytes_blob_like_form_data():
    recorder = Recorder({"data": {}})
    sdk = make_sdk(recorder)

    sdk.announcements.admin.upload_image("ann-1", b"x")

    assert b'name="image"; filename="blob"' in recorder.last.content
