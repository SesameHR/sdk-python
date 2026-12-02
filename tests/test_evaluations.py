import json

import httpx
from conftest import Recorder, make_sdk

from sesamehr.modules.evaluations import ORG_CHART_COLORS

POLL = "/private/poll/v1"


def body(recorder):
    return json.loads(recorder.last.content) if recorder.last.content else None


def query(recorder):
    return sorted(recorder.last.url.params.multi_items())


def sdk_with(payload=None):
    recorder = Recorder(payload if payload is not None else {"data": {}})
    return recorder, make_sdk(recorder)


# --- Evaluations ---


def test_list_calls_evaluations_endpoint_with_default_limit():
    recorder, sdk = sdk_with({"data": [{"id": "ev-1", "title": "Q3"}]})

    evaluations = sdk.evaluations.list()

    assert recorder.last.url.path == f"{POLL}/evaluations"
    assert query(recorder) == [("limit", "20")]
    assert evaluations[0].title == "Q3"


def test_list_passes_filters():
    recorder, sdk = sdk_with({"data": []})

    sdk.evaluations.list(form_type="performance", publish_type="active", limit=5)

    assert query(recorder) == [("formType", "performance"), ("limit", "5"), ("publishType", "active")]


def test_detail_fetches_by_id():
    recorder, sdk = sdk_with({"data": {"id": "eval-1"}})

    assert sdk.evaluations.detail("eval-1").id == "eval-1"
    assert recorder.last.url.path == f"{POLL}/evaluations/eval-1"


def test_create_evaluation_posts_with_defaults_and_explicit_null_description():
    recorder, sdk = sdk_with({"data": {"id": "eval-1"}})

    created = sdk.evaluations.create_evaluation(form_id="form-1", evaluation_type="poll")

    assert (recorder.last.method, recorder.last.url.path) == ("POST", f"{POLL}/evaluations")
    assert body(recorder) == {
        "formId": "form-1",
        "evaluationType": "poll",
        "title": "",
        "description": None,
        "anonymous": False,
        "publishType": "draft",
        "scheduleType": "manual",
    }
    assert created.id == "eval-1"


def test_create_evaluation_passes_explicit_values():
    recorder, sdk = sdk_with()

    sdk.evaluations.create_evaluation(
        form_id="form-1",
        evaluation_type="evaluation",
        title="Q3",
        description="<p>d</p>",
        anonymous=True,
        publish_type="active",
        schedule_type="automatic",
        show_results=False,
    )

    assert body(recorder) == {
        "formId": "form-1",
        "evaluationType": "evaluation",
        "title": "Q3",
        "description": "<p>d</p>",
        "anonymous": True,
        "publishType": "active",
        "scheduleType": "automatic",
        "showResults": False,
    }


def test_update_evaluation_puts_a_full_payload_with_defaults_when_empty():
    recorder, sdk = sdk_with()

    sdk.evaluations.update_evaluation("eval-1")

    assert (recorder.last.method, recorder.last.url.path) == ("PUT", f"{POLL}/evaluations/eval-1")
    assert body(recorder) == {
        "title": "",
        "description": None,
        "anonymous": False,
        "formId": None,
        "publishType": "draft",
        "scheduleType": "manual",
        "showResults": False,
    }


def test_update_evaluation_passes_explicit_fields_through():
    recorder, sdk = sdk_with()

    sdk.evaluations.update_evaluation(
        "eval-1", title="Q3", form_id="form-9", publish_type="active", schedule_type="automatic", show_results=True
    )

    assert body(recorder) == {
        "title": "Q3",
        "description": None,
        "anonymous": False,
        "formId": "form-9",
        "publishType": "active",
        "scheduleType": "automatic",
        "showResults": True,
    }


def test_update_schedule_puts_a_nested_config_verbatim():
    recorder = Recorder(lambda request: httpx.Response(204))
    sdk = make_sdk(recorder)
    recurrence = {
        "type": "daily",
        "cancelNextShipments": False,
        "start": {"weekDay": None, "monthDay": None, "month": 1, "hour": "09:00"},
        "end": {"days": None, "hour": "23:59"},
    }
    one_time = {"start": {"hour": "08:20", "date": "2026-07-13"}, "end": None}

    assert sdk.evaluations.update_schedule("eval-1", recurrence=recurrence, one_time=one_time) is None

    assert (recorder.last.method, recorder.last.url.path) == ("PUT", f"{POLL}/evaluations/eval-1/scheduled")
    assert body(recorder) == {"scheduled": {"recurrence": recurrence, "one_time": one_time}}


def test_update_schedule_omits_unset_keys_and_sends_explicit_null():
    recorder, sdk = sdk_with()

    sdk.evaluations.update_schedule("eval-1", recurrence=None)

    assert body(recorder) == {"scheduled": {"recurrence": None}}


def test_duplicate_copies_into_the_configured_company_by_default():
    recorder, sdk = sdk_with()

    sdk.evaluations.duplicate("eval-1")

    assert recorder.last.url.path == f"{POLL}/evaluations/evaluations-copy/eval-1"
    assert body(recorder) == {"companies": ["company-1"]}


def test_duplicate_accepts_explicit_companies_and_fields():
    recorder, sdk = sdk_with()

    sdk.evaluations.duplicate("eval-1", companies=["comp-2", "comp-3"], fields=["title"])
    assert body(recorder) == {"companies": ["comp-2", "comp-3"], "fields": ["title"]}

    # TS spreads `fields` whenever it is truthy; an empty array is truthy in JS.
    sdk.evaluations.duplicate("eval-1", fields=[])
    assert body(recorder) == {"companies": ["company-1"], "fields": []}


def test_update_publish_type_and_cancel_next_shipment():
    recorder, sdk = sdk_with()

    sdk.evaluations.update_publish_type("eval-1", "inactive")
    assert (recorder.last.method, recorder.last.url.path) == ("PUT", f"{POLL}/evaluations/publish-types/eval-1")
    assert body(recorder) == {"publishType": "inactive"}

    sdk.evaluations.cancel_next_shipment("eval-1")
    assert body(recorder) == {"publishType": "draft"}


def test_send_reminder_posts_an_empty_body():
    recorder, sdk = sdk_with()

    sdk.evaluations.send_reminder("eval-1")

    assert recorder.last.method == "POST"
    assert recorder.last.url.path == f"{POLL}/entity-reference-evaluations/entities-pending-to-answer/eval-1"
    assert body(recorder) == {}


# --- Forms ---


def test_create_form_posts_type_with_empty_title_and_description_defaults():
    recorder, sdk = sdk_with({"data": {"id": "form-1"}})

    form = sdk.evaluations.create_form(type="standard")

    assert recorder.last.url.path == f"{POLL}/forms"
    assert body(recorder) == {"type": "standard", "title": "", "description": ""}
    assert form.id == "form-1"


def test_create_form_passes_explicit_title_and_description():
    recorder, sdk = sdk_with()

    sdk.evaluations.create_form(type="work_environment", title="Clima 2026", description="<p>hola</p>")

    assert body(recorder) == {"type": "work_environment", "title": "Clima 2026", "description": "<p>hola</p>"}


def test_forms_lists_with_pagination_and_filters():
    recorder, sdk = sdk_with({"data": []})

    sdk.evaluations.forms()
    assert recorder.last.url.path == f"{POLL}/forms"
    assert query(recorder) == [("limit", "20"), ("page", "1")]

    sdk.evaluations.forms(title="clima", type="work_environment")
    assert query(recorder) == [
        ("limit", "20"),
        ("page", "1"),
        ("title[contains]", "clima"),
        ("type[in][]", "work_environment"),
    ]

    # Empty strings are falsy in TS: no filter is sent.
    sdk.evaluations.forms(title="", type="")
    assert query(recorder) == [("limit", "20"), ("page", "1")]


def test_default_forms_uses_the_configured_company_by_default():
    recorder, sdk = sdk_with({"data": []})

    sdk.evaluations.default_forms()
    assert recorder.last.url.path == f"{POLL}/forms/companies/company-1/default-forms"
    assert query(recorder) == [("limit", "300"), ("page", "1")]

    sdk.evaluations.default_forms(company_id="comp-9", limit=50, page=2)
    assert recorder.last.url.path == f"{POLL}/forms/companies/comp-9/default-forms"
    assert query(recorder) == [("limit", "50"), ("page", "2")]


def test_form_form_types_and_form_evaluations():
    recorder, sdk = sdk_with({"data": {"id": "form-1", "showScore": True}})

    assert sdk.evaluations.form("form-1").show_score is True
    assert recorder.last.url.path == f"{POLL}/forms/form-1"

    assert sdk.evaluations.form_evaluations("form-1").id == "form-1"
    assert recorder.last.url.path == f"{POLL}/forms/form-1/evaluations"

    recorder.responses = {"data": [{"type": "standard"}]}
    assert sdk.evaluations.form_types()[0].type == "standard"
    assert recorder.last.url.path == f"{POLL}/forms/companies/form-types"


def test_form_evaluations_returns_the_empty_list_as_is():
    _, sdk = sdk_with({"data": []})

    assert sdk.evaluations.form_evaluations("form-1") == []


# --- Assignees ---


def test_assignee_listings():
    recorder, sdk = sdk_with({"data": [{"employeeId": "e1", "firstName": "Ana"}]})

    assignees = sdk.evaluations.assigned_employees("eval-1")
    assert recorder.last.url.path == f"{POLL}/entity-reference-evaluations/evaluations/eval-1/assigned-evaluation"
    assert query(recorder) == [("limit", "20"), ("page", "1")]
    assert assignees[0].first_name == "Ana"

    sdk.evaluations.evaluated_employees("eval-1", limit=50, page=2)
    assert recorder.last.url.path == f"{POLL}/employees-evaluated/eval-1/employees"
    assert query(recorder) == [("limit", "50"), ("page", "2")]

    sdk.evaluations.evaluators("eval-1")
    assert recorder.last.url.path == f"{POLL}/evaluators-group/eval-1/employees"
    assert query(recorder) == [("limit", "20"), ("page", "1")]


# --- Blocks ---


def test_blocks_lists_with_pagination():
    recorder, sdk = sdk_with({"data": [{"id": "b1", "order": 0}]})

    sdk.evaluations.blocks("form-1")

    assert recorder.last.url.path == f"{POLL}/blocks/forms/form-1"
    assert query(recorder) == [("limit", "100"), ("page", "1")]


def test_block_crud():
    recorder, sdk = sdk_with({"data": {"id": "block-1"}})

    assert sdk.evaluations.create_block("form-1", title="Objetivos", order=1) == {"id": "block-1"}
    assert (recorder.last.method, recorder.last.url.path) == ("POST", f"{POLL}/blocks/forms/form-1")
    assert body(recorder) == {"title": "Objetivos", "order": 1}

    sdk.evaluations.create_block("form-1")
    assert body(recorder) == {}

    assert sdk.evaluations.block("block-1").id == "block-1"
    assert recorder.last.url.path == f"{POLL}/blocks/block-1"

    sdk.evaluations.update_block("block-1", title="Nuevo título")
    assert (recorder.last.method, recorder.last.url.path) == ("PUT", f"{POLL}/blocks/block-1")
    assert body(recorder) == {"title": "Nuevo título"}

    sdk.evaluations.delete_block("block-1")
    assert (recorder.last.method, recorder.last.url.path) == ("DELETE", f"{POLL}/blocks/block-1")
    assert recorder.last.content == b""


def test_sub_block_crud():
    recorder, sdk = sdk_with({"data": {"id": "sub-1"}})

    sdk.evaluations.create_sub_block("block-1", title="Sub", order=1)
    assert (recorder.last.method, recorder.last.url.path) == ("POST", f"{POLL}/sub-blocks/blocks/block-1")
    assert body(recorder) == {"title": "Sub", "order": 1}

    sdk.evaluations.create_sub_block("block-1")
    assert body(recorder) == {}

    sdk.evaluations.update_sub_block("sub-1", title="Nuevo")
    assert (recorder.last.method, recorder.last.url.path) == ("PUT", f"{POLL}/sub-blocks/sub-1")
    assert body(recorder) == {"title": "Nuevo"}

    sdk.evaluations.delete_sub_block("sub-1")
    assert (recorder.last.method, recorder.last.url.path) == ("DELETE", f"{POLL}/sub-blocks/sub-1")


# --- Questions and options ---


def test_question_crud():
    recorder, sdk = sdk_with({"data": {"id": "q-1", "type": "radio", "order": 2}})

    question = sdk.evaluations.create_question("poll-1", name="¿Cómo estás?", type="radio", order=2)
    assert (recorder.last.method, recorder.last.url.path) == ("POST", "/api/v3/polls/poll-1/questions")
    assert body(recorder) == {"name": "¿Cómo estás?", "type": "radio", "order": 2}
    assert question.type == "radio"

    sdk.evaluations.question("q-1")
    assert recorder.last.url.path == "/api/v3/questions/q-1"

    sdk.evaluations.update_question("q-1", name="Nuevo enunciado", block="block-1", sub_block_id="sub-1")
    assert (recorder.last.method, recorder.last.url.path) == ("PUT", "/api/v3/questions/q-1")
    assert body(recorder) == {"name": "Nuevo enunciado", "block": "block-1", "subBlockId": "sub-1"}

    sdk.evaluations.delete_question("q-1")
    assert (recorder.last.method, recorder.last.url.path) == ("DELETE", "/api/v3/questions/q-1")


def test_create_question_sends_options_verbatim():
    recorder, sdk = sdk_with()

    sdk.evaluations.create_question("poll-1", name="Q", type="radio", options=[{"option": "A", "color": None}])

    assert body(recorder) == {"name": "Q", "type": "radio", "options": [{"option": "A", "color": None}]}


def test_duplicate_question_posts_without_body():
    recorder, sdk = sdk_with({"data": {"id": "q-2"}})

    assert sdk.evaluations.duplicate_question("eval-1", "q-1").id == "q-2"

    assert recorder.last.method == "POST"
    assert recorder.last.url.path == f"{POLL}/questions/evaluations/eval-1/duplicate/q-1"
    assert recorder.last.content == b""


def test_question_option_crud():
    recorder, sdk = sdk_with({"data": {"id": "opt-1", "question": {"id": "q-1"}}})

    sdk.evaluations.create_question_option("q-1", option="Sí", order=1, score=10)
    assert (recorder.last.method, recorder.last.url.path) == ("POST", "/api/v3/questions/q-1/question-options")
    assert body(recorder) == {"option": "Sí", "order": 1, "score": 10}

    sdk.evaluations.create_question_option("q-1")
    assert body(recorder) == {}

    option = sdk.evaluations.question_option("opt-1")
    assert recorder.last.url.path == "/api/v3/question-options/opt-1"
    assert option.question.id == "q-1"

    sdk.evaluations.update_question_option("opt-1", option="No", knockout=True)
    assert (recorder.last.method, recorder.last.url.path) == ("PUT", "/api/v3/question-options/opt-1")
    assert body(recorder) == {"option": "No", "knockout": True}

    sdk.evaluations.delete_question_option("opt-1")
    assert (recorder.last.method, recorder.last.url.path) == ("DELETE", "/api/v3/question-options/opt-1")

    recorder.responses = {"data": [{"id": "opt-1", "color": "ssm-lime"}]}
    assert sdk.evaluations.question_options("q-1")[0].color == "ssm-lime"
    assert recorder.last.url.path == "/api/v3/questions/q-1/question-options"


def test_org_chart_colors_has_the_30_palette_keys():
    keys = list(ORG_CHART_COLORS)
    assert len(keys) == 30
    assert len([key for key in keys if key.startswith("ssm-")]) == 18
    assert len([key for key in keys if key.startswith("ssmv2-")]) == 12
    assert ORG_CHART_COLORS["ssm-purple"] == ORG_CHART_COLORS["ssm-intense-purple"] == "#a998d4"


# --- Results and answers ---


def test_results_my_evaluations_and_pending():
    recorder, sdk = sdk_with({"data": {"evaluationId": "eval-1", "totalAnswers": 3, "answers": []}})

    assert sdk.evaluations.results("eval-1").total_answers == 3
    assert recorder.last.url.path == f"{POLL}/form-answers/evaluations-results/eval-1"

    recorder.responses = {"data": [{"evaluationId": "eval-1"}]}
    assert sdk.evaluations.my_evaluations(search="q3")[0].evaluation_id == "eval-1"
    assert recorder.last.url.path == f"{POLL}/evaluations/employees-all-forms"
    assert query(recorder) == [("limit", "20"), ("orderType", "desc"), ("publishType", "active"), ("search", "q3")]

    sdk.evaluations.pending()
    assert recorder.last.url.path == f"{POLL}/entity-reference-evaluations"
    assert query(recorder) == []


def test_employee_answers_fetches_an_assignment_with_answers():
    recorder, sdk = sdk_with({"data": [{"id": "form-1", "answeredAt": None, "questions": [{"answer": "4"}]}]})

    forms = sdk.evaluations.employee_answers("emp-1", "ere-1")

    assert recorder.last.url.path == f"{POLL}/evaluations/employees/emp-1"
    assert query(recorder) == [("entityReferenceEvaluationId", "ere-1")]
    assert forms[0].questions == [{"answer": "4"}]


def test_submit_employee_answers_defaults_to_completed_and_keeps_null_answers():
    recorder = Recorder(lambda request: httpx.Response(204))
    sdk = make_sdk(recorder)
    answers = [{"questionId": "q-1", "questionOptionIds": ["opt-1"], "answer": None}]

    sdk.evaluations.submit_employee_answers("ere-1", answers=answers)

    assert (recorder.last.method, recorder.last.url.path) == (
        "POST",
        f"{POLL}/form-answers/employee-evaluation/ere-1",
    )
    assert body(recorder) == {"answers": answers, "formAnswerStatus": "completed"}


def test_submit_employee_answers_honors_an_explicit_status():
    recorder = Recorder(lambda request: httpx.Response(204))
    sdk = make_sdk(recorder)

    sdk.evaluations.submit_employee_answers(
        "ere-1", answers=[{"questionId": "q-1", "answer": "hello"}], form_answer_status="incomplete"
    )

    assert body(recorder)["formAnswerStatus"] == "incomplete"
