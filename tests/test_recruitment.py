import json

import httpx

from conftest import Recorder, make_sdk
from sesamehr.modules.recruitment import CandidateDetail, CandidatePipelineStatus, VacancyAvatar, VacancyPortal

PAGE = {"data": [], "meta": {"total": 0, "page": 1, "lastPage": 1, "perPage": 20}}
BASE = "https://back-eu1.sesametime.com"


def _body(request: httpx.Request):
    return json.loads(request.content) if request.content else None


def _params(request: httpx.Request) -> list[tuple[str, str]]:
    return sorted(request.url.params.multi_items())


# --- ported from src/modules/recruitment.test.ts -----------------------------


def test_candidate_history_gets_the_candidate_history_path():
    recorder = Recorder(PAGE)
    make_sdk(recorder).recruitment.candidate_history("c1")
    assert recorder.last.method == "GET"
    assert recorder.last.url.path == "/api/v3/candidate/c1/candidate-history"
    assert _params(recorder.last) == [("limit", "20"), ("page", "1")]


def test_create_candidate_posts_to_the_session_company_candidates_path():
    recorder = Recorder({"data": {"id": "c-9", "firstName": "X"}})
    result = make_sdk(recorder).recruitment.create_candidate(first_name="X", last_name="Y", type="new")
    assert recorder.last.method == "POST"
    assert recorder.last.url.path == "/api/v3/companies/company-1/candidates"
    assert _body(recorder.last) == {"firstName": "X", "lastName": "Y", "type": "new"}
    assert isinstance(result, CandidateDetail)
    assert result.id == "c-9"


def test_update_candidate_hydrates_then_puts_a_full_replace():
    current = {
        "id": "c1",
        "firstName": "A",
        "lastName": "B",
        "email": "a@b.c",
        "phone": "600",
        "type": "new",
        "vacancyId": "v1",
        "statusId": "s1",
        "linkedInURL": None,
        "gender": None,
        "evaluation": 4,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"data": current})
        return httpx.Response(200, json={"data": {**current, "firstName": "New"}})

    recorder = Recorder(handler)
    result = make_sdk(recorder).recruitment.update_candidate("c1", first_name="New")

    get, put = recorder.requests
    assert get.method == "GET"
    assert get.url.path == "/private/recruitment/v1/candidates/c1"
    assert put.method == "PUT"
    assert put.url.path == "/api/v3/candidates/c1"
    # Fields the current candidate lacks are left out; null ones are sent as null.
    assert _body(put) == {
        "companyId": "company-1",
        "firstName": "New",
        "lastName": "B",
        "email": "a@b.c",
        "phone": "600",
        "type": "new",
        "vacancyId": "v1",
        "statusId": "s1",
        "linkedInURL": None,
        "gender": None,
    }
    assert result.first_name == "New"


def test_vacancy_categories_gets_the_category_path_for_the_session_company():
    recorder = Recorder(PAGE)
    make_sdk(recorder).recruitment.vacancy_categories()
    assert recorder.last.url.path == "/api/v3/vacancies/company-1/category-vacancies"
    assert _params(recorder.last) == []


def test_delete_vacancy_deletes_the_vacancy():
    recorder = Recorder(lambda request: httpx.Response(204))
    assert make_sdk(recorder).recruitment.delete_vacancy("v1") is None
    assert recorder.last.method == "DELETE"
    assert recorder.last.url.path == "/api/v3/vacancies/v1"
    assert recorder.last.content == b""


def test_delete_candidate_deletes_the_candidate():
    recorder = Recorder(lambda request: httpx.Response(204))
    make_sdk(recorder).recruitment.delete_candidate("c1")
    assert recorder.last.method == "DELETE"
    assert recorder.last.url.path == "/api/v3/candidates/c1"


# --- the rest of the public surface ------------------------------------------


def test_vacancies_uses_company_id_and_search():
    recorder = Recorder(PAGE)
    make_sdk(recorder).recruitment.vacancies(search="dev", status="open")
    assert recorder.last.url.path == "/api/v3/companies/company-1/vacancies"
    assert _params(recorder.last) == sorted(
        [("limit", "20"), ("page", "1"), ("status", "open"), ("name[contains]", "dev"), ("orderBy", "createdAt desc")]
    )


def test_vacancies_skips_empty_search():
    recorder = Recorder(PAGE)
    make_sdk(recorder).recruitment.vacancies(search="", limit=5, page=2)
    assert _params(recorder.last) == sorted([("limit", "5"), ("page", "2"), ("orderBy", "createdAt desc")])


def test_totals_and_vacancy_unwrap_data():
    recorder = Recorder({"data": {"id": "v1", "total": 3, "open": 1, "statusValidationAI": "OK", "avatar": {"type": "icon"}}})
    sdk = make_sdk(recorder)
    assert sdk.recruitment.totals().total == 3
    assert recorder.last.url.path == "/api/v3/vacancies-totals"
    vacancy = sdk.recruitment.vacancy("v1")
    assert recorder.last.url.path == "/api/v3/vacancies/v1"
    assert vacancy.status_validation_ai == "OK"
    assert vacancy.avatar.type == "icon"


def test_candidates_query():
    recorder = Recorder(PAGE)
    make_sdk(recorder).recruitment.candidates("v1", search="ana")
    assert recorder.last.url.path == "/api/v3/companies/company-1/candidates"
    assert _params(recorder.last) == sorted(
        [("vacancyId", "v1"), ("limit", "20"), ("page", "1"), ("search", "ana"), ("orderBy", "createdAt desc")]
    )


def test_candidate_detail_reviews_comments_managers():
    recorder = Recorder({"data": {"id": "c1", "linkedInURL": "https://in/x", "imageProfileURL": "img"}})
    sdk = make_sdk(recorder)
    detail = sdk.recruitment.candidate("c1")
    assert recorder.last.url.path == "/private/recruitment/v1/candidates/c1"
    assert detail.linked_in_url == "https://in/x"
    assert detail.image_profile_url == "img"

    sdk.recruitment.candidate_reviews("c1")
    assert recorder.last.url.path == "/private/recruitment/v1/candidates-review/candidates/c1"

    recorder.responses = PAGE
    sdk.recruitment.vacancy_comments("v1", limit=5)
    assert recorder.last.url.path == "/private/recruitment/v1/vacancies/v1/comments"
    assert _params(recorder.last) == [("limit", "5"), ("page", "1")]

    sdk.recruitment.vacancy_managers("v1", page=3)
    assert recorder.last.url.path == "/private/recruitment/v1/vacancy-managers/v1"
    assert _params(recorder.last) == [("limit", "20"), ("page", "3")]


def test_create_vacancy_sends_only_given_fields_and_models_as_camel_case():
    recorder = Recorder({"data": {"id": "v-new"}})
    pipeline = {"new": [CandidatePipelineStatus(id="s1", name="New", order=1, count=0)]}
    result = make_sdk(recorder).recruitment.create_vacancy(
        name="Dev",
        candidate_status=pipeline,
        address_line1="Main St",
        avatar=VacancyAvatar(type="icon", value=None, color="#fff"),
    )
    assert result == {"id": "v-new"}
    assert recorder.last.method == "POST"
    assert recorder.last.url.path == "/private/recruitment/v1/vacancies"
    assert _body(recorder.last) == {
        "name": "Dev",
        "candidateStatus": {"new": [{"id": "s1", "name": "New", "order": 1, "count": 0}]},
        "avatar": {"type": "icon", "value": None, "color": "#fff"},
        "addressLine1": "Main St",
    }


def test_update_vacancy_puts_params():
    recorder = Recorder(lambda request: httpx.Response(204))
    result = make_sdk(recorder).recruitment.update_vacancy("v1", candidate_status={}, name="Dev 2", form_fields={"cv": True})
    assert result is None
    assert recorder.last.method == "PUT"
    assert recorder.last.url.path == "/private/recruitment/v1/vacancies/v1"
    assert _body(recorder.last) == {"candidateStatus": {}, "name": "Dev 2", "formFields": {"cv": True}}


def test_publish_vacancy_defaults_to_the_sesame_portal():
    recorder = Recorder({"data": None})
    sdk = make_sdk(recorder)
    sdk.recruitment.publish_vacancy("v1")
    assert recorder.last.url.path == "/private/recruitment/v1/vacancies/v1/publish"
    assert _body(recorder.last) == {"portals": [{"name": "sesame", "isActived": True}]}

    sdk.recruitment.publish_vacancy("v1", [VacancyPortal(name="indeed", is_actived=True), {"name": "infojobs", "isActived": False, "config": None}])
    assert _body(recorder.last) == {
        "portals": [{"name": "indeed", "isActived": True}, {"name": "infojobs", "isActived": False, "config": None}]
    }


def test_upload_vacancy_image_is_multipart_image_part():
    recorder = Recorder({"data": None})
    make_sdk(recorder).recruitment.upload_vacancy_image("v1", b"PNGDATA", file_name="cover.png")
    request = recorder.last
    assert request.method == "POST"
    assert request.url.path == "/private/recruitment/v1/vacancies/v1/image"
    assert request.headers["content-type"].startswith("multipart/form-data")
    assert b'name="image"; filename="cover.png"' in request.content
    assert b"PNGDATA" in request.content


def test_candidate_status_mutations():
    recorder = Recorder(lambda request: httpx.Response(204))
    sdk = make_sdk(recorder)

    sdk.recruitment.update_candidates_status(candidate_ids=["c1", "c2"], new_status_id="s2")
    assert recorder.last.method == "PUT"
    assert recorder.last.url.path == "/private/recruitment/v1/candidates/change-status-for-candidates"
    assert _body(recorder.last) == {"candidateIds": ["c1", "c2"], "newStatusId": "s2"}

    sdk.recruitment.bulk_update_candidates_status(old_status_id="s1", new_status_id="s2", notify=True)
    assert recorder.last.url.path == "/private/recruitment/v1/candidates/bulk/change-status-for-candidates"
    assert _body(recorder.last) == {"oldStatusId": "s1", "newStatusId": "s2", "notify": True}

    sdk.recruitment.promote_candidate("c1", "company-9")
    assert recorder.last.url.path == "/private/recruitment/v1/candidates/c1/promote-internal"
    assert _body(recorder.last) == {"companyId": "company-9"}


def test_reviews_comments_and_managers_mutations():
    recorder = Recorder({"data": {"id": "m-1"}})
    sdk = make_sdk(recorder)

    sdk.recruitment.add_candidate_review(candidate_id="c1", rating=5)
    assert recorder.last.method == "POST"
    assert recorder.last.url.path == "/private/recruitment/v1/candidates-review"
    assert _body(recorder.last) == {"candidateId": "c1", "rating": 5}

    sdk.recruitment.add_vacancy_comment("v1", "Looks good")
    assert recorder.last.url.path == "/private/recruitment/v1/vacancies/v1/comments"
    assert _body(recorder.last) == {"comment": "Looks good"}

    assert sdk.recruitment.assign_vacancy_manager(employee_id="e1", vacancy_id="v1", role_type="primary") == {"id": "m-1"}
    assert recorder.last.url.path == "/private/recruitment/v1/vacancy-managers"
    assert _body(recorder.last) == {"employeeId": "e1", "vacancyId": "v1", "roleType": "primary"}


def test_candidate_statuses_returns_a_pipeline():
    recorder = Recorder({"data": {"new": [{"id": "s1", "name": "New", "order": 1, "count": 2}], "hired": []}})
    pipeline = make_sdk(recorder).recruitment.candidate_statuses("v1")
    assert recorder.last.url.path == "/private/recruitment/v1/candidate-status/vacancies/v1"
    assert pipeline["new"][0].count == 2
    assert pipeline["hired"] == []


def test_create_candidate_internal_posts_to_the_company_path():
    recorder = Recorder({"data": {"id": "c-2"}})
    result = make_sdk(recorder).recruitment.create_candidate_internal(
        vacancy_id="v1", first_name="A", last_name="B", type="qualified", email="a@b.c", phone="600", linked_in_url="https://in/a"
    )
    assert result == {"id": "c-2"}
    assert recorder.last.url.path == "/private/recruitment/v1/candidates/companies/company-1/candidate-internal"
    assert _body(recorder.last) == {
        "vacancyId": "v1",
        "firstName": "A",
        "lastName": "B",
        "type": "qualified",
        "email": "a@b.c",
        "phone": "600",
        "linkedInURL": "https://in/a",
    }


def test_unassign_candidate_from_vacancy_sends_explicit_nulls():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={"data": {"firstName": "A", "vacancyId": "v1", "statusId": "s1"}})
        return httpx.Response(200, json={"data": {}})

    recorder = Recorder(handler)
    assert make_sdk(recorder).recruitment.unassign_candidate_from_vacancy("c1") is None
    assert _body(recorder.last) == {"companyId": "company-1", "firstName": "A", "vacancyId": None, "statusId": None}


def test_vacancy_verifications_and_verify():
    recorder = Recorder(PAGE)
    sdk = make_sdk(recorder)
    sdk.recruitment.vacancy_verifications(search="spam")
    assert recorder.last.url.path == "/private/recruitment/v1/vacancy-verifications/companies/company-1"
    assert _params(recorder.last) == sorted([("limit", "20"), ("page", "1"), ("name[contains]", "spam")])

    recorder.responses = lambda request: httpx.Response(204)
    sdk.recruitment.verify_subscription("sub-1")
    assert recorder.last.method == "PUT"
    assert recorder.last.url.path == "/private/recruitment/v1/entity-reference-verifications/subscriptions/sub-1/verify"
    assert recorder.last.content == b""
    assert "content-type" not in recorder.last.headers

    sdk.recruitment.verify_vacancy_verification("vv-1")
    assert recorder.last.url.path == "/private/recruitment/v1/vacancy-verifications/vv-1/verify"


def test_deletes_and_portals():
    recorder = Recorder(lambda request: httpx.Response(204))
    sdk = make_sdk(recorder)
    sdk.recruitment.delete_vacancy_comment("v1", "cm-1")
    assert recorder.last.method == "DELETE"
    assert recorder.last.url.path == "/private/recruitment/v1/vacancies/v1/comments/cm-1"
    sdk.recruitment.delete_candidate_review("r-1")
    assert recorder.last.url.path == "/private/recruitment/v1/candidates-review/r-1"

    recorder.responses = {"data": [{"name": "indeed", "isActived": True, "publishedVacanciesCount": 2}]}
    portals = sdk.recruitment.vacancy_portals("v1")
    assert recorder.last.url.path == "/private/recruitment/v1/vacancies/v1/portals"
    assert portals[0].published_vacancies_count == 2


def test_requests_use_the_rest_base_url():
    recorder = Recorder({"data": {}})
    make_sdk(recorder).recruitment.totals()
    assert str(recorder.last.url).startswith(BASE)
