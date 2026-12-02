from conftest import Recorder, make_sdk


def test_list_defaults_to_the_session_company_catalog():
    recorder = Recorder({"data": [{"id": "tpl-1", "name": "Office", "type": "Fijo"}]})
    sdk = make_sdk(recorder)

    templates = sdk.schedule_templates.list()

    assert recorder.last.url.path == "/api/v3/companies/company-1/schedule-templates"
    assert recorder.last.url.query == b""
    assert templates[0].type == "Fijo"


def test_list_honors_company_and_params():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.schedule_templates.list("company-9", params={"page": 2})

    assert recorder.last.url.path == "/api/v3/companies/company-9/schedule-templates"
    assert recorder.last.url.params["page"] == "2"


def test_for_employee_defaults_to_the_session_employee():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.schedule_templates.for_employee()

    assert recorder.last.url.path == "/api/v3/employees/employee-1/schedule-templates"


def test_for_employee_honors_an_explicit_employee_id():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.schedule_templates.for_employee("emp-9")

    assert recorder.last.url.path == "/api/v3/employees/emp-9/schedule-templates"
