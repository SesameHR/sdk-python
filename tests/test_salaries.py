from conftest import Recorder, make_sdk


def test_roster_defaults_company_and_forwards_required_params():
    recorder = Recorder({"data": {"rows": []}})
    sdk = make_sdk(recorder)

    result = sdk.salaries.roster("2026-01-01", "2026-01-31", period="monthly", currency="EUR")

    assert recorder.last.url.path == "/api/v3/companies/company-1/contracts-for-payroll"
    assert sorted(recorder.last.url.params.multi_items()) == [
        ("currency", "EUR"),
        ("from", "2026-01-01"),
        ("period", "monthly"),
        ("to", "2026-01-31"),
    ]
    assert result == {"rows": []}


def test_roster_honors_company_and_extra_params():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.salaries.roster(
        "a", "b", period="monthly", currency="EUR", company_id="company-9", params={"employeeIds": ["e1"]}
    )

    assert recorder.last.url.path == "/api/v3/companies/company-9/contracts-for-payroll"
    assert recorder.last.url.params.get_list("employeeIds[]") == ["e1"]
    assert recorder.last.url.params["period"] == "monthly"


def test_history_defaults_employee_and_sends_no_query():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.salaries.history()

    assert recorder.last.url.path == "/api/v3/employees/employee-1/salaries"
    assert recorder.last.url.query == b""


def test_history_maps_filters_to_camel_case():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.salaries.history("emp-3", start_date="2026-01-01", current=True, show_all_salaries=False)

    assert recorder.last.url.path == "/api/v3/employees/emp-3/salaries"
    assert sorted(recorder.last.url.params.multi_items()) == [
        ("current", "true"),
        ("showAllSalaries", "false"),
        ("startDate", "2026-01-01"),
    ]


def test_history_keeps_params_keys_not_set_as_kwargs():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.salaries.history(params={"startDate": "2026-02-01"})

    assert recorder.last.url.params.multi_items() == [("startDate", "2026-02-01")]


def test_current_hits_the_current_salary_endpoint():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.salaries.current("emp-7")

    assert recorder.last.url.path == "/api/v3/employees/emp-7/current-salary"


def test_gender_report_defaults_company():
    recorder = Recorder()
    sdk = make_sdk(recorder)

    sdk.salaries.gender_report()
    assert recorder.last.url.path == "/api/v3/reports/company-1/gender-employees"

    sdk.salaries.gender_report_statistics("company-2", params={"year": 2026})
    assert recorder.last.url.path == "/api/v3/reports/company-2/gender-employees-statistics"
    assert recorder.last.url.params["year"] == "2026"
