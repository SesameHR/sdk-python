from conftest import Recorder, make_sdk
from sesamehr.modules.job_charges import JobCharge

PAGE = {"data": [{"id": "jc-1", "name": "Engineer"}], "meta": {"total": 1, "page": 1, "lastPage": 1, "perPage": 20}}


def _params(request):
    return sorted(request.url.params.multi_items())


def test_list_defaults_and_name_filter():
    recorder = Recorder(PAGE)
    sdk = make_sdk(recorder)

    page = sdk.job_charges.list()
    assert recorder.last.method == "GET"
    assert recorder.last.url.path == "/private/core/v3/job-charge"
    assert _params(recorder.last) == sorted([("limit", "20"), ("page", "1"), ("orderBy", "name asc")])
    assert page.data[0].name == "Engineer"

    sdk.job_charges.list(name="eng", limit=5, page=2)
    assert _params(recorder.last) == sorted(
        [("limit", "5"), ("page", "2"), ("orderBy", "name asc"), ("name[contains]", "eng")]
    )

    sdk.job_charges.list(name="")
    assert ("name[contains]", "") not in _params(recorder.last)


def test_detail_with_and_without_children():
    recorder = Recorder({"data": {"id": "jc-1", "name": "Lead", "children": [{"id": "jc-2", "name": "Dev"}]}})
    sdk = make_sdk(recorder)

    charge = sdk.job_charges.detail("jc-1")
    assert recorder.last.url.path == "/private/core/v3/job-charge/jc-1"
    assert _params(recorder.last) == []
    assert isinstance(charge, JobCharge)
    assert charge.children[0].name == "Dev"

    sdk.job_charges.detail("jc-1", True)
    assert _params(recorder.last) == [("withChildren", "true")]


def test_employees_paginates():
    recorder = Recorder({"data": [{"id": "x", "employeeId": "e1", "firstName": "Ana"}], "meta": {}})
    page = make_sdk(recorder).job_charges.employees("jc-1", page=3)
    assert recorder.last.url.path == "/private/core/v3/employee-job-charge/jc-1/employees"
    assert _params(recorder.last) == [("limit", "20"), ("page", "3")]
    assert page.data[0].employee_id == "e1"
