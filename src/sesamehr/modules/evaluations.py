from __future__ import annotations

import builtins
from typing import Any

from pydantic import Field

from .._base import SesameModel
from .._unset import UNSET, omit_unset
from ..config import ResolvedConfig
from ..http import HttpClient

_POLL = "/private/poll/v1"
_V3 = "/api/v3"

# Default color palette for organization-chart question options, mirroring the
# front-end `src/api/static/colors.js`. `QuestionOption.color` stores the KEY
# (e.g. `ssm-lime`), not the hex. 30 colors in picker order (18 `ssm-*` + 12
# `ssmv2-*`); `ssm-purple` and `ssm-intense-purple` share `#a998d4`.
ORG_CHART_COLORS: dict[str, str] = {
    "ssm-salmon": "#f5c3a7",
    "ssm-lime": "#bdeffa",
    "ssm-banana": "#eddf92",
    "ssm-sand": "#b1f0e0",
    "ssm-coral": "#ff9984",
    "ssm-orange": "#dbc3b1",
    "ssm-soft-pink": "#ffd9ce",
    "ssm-rose": "#e6c0c0",
    "ssm-light-green": "#bc7f7f",
    "ssm-turquoise": "#94dfcc",
    "ssm-green": "#5ebea3",
    "ssm-light-indigo": "#95bfed",
    "ssm-indigo": "#6489e1",
    "ssm-purple": "#a998d4",
    "ssm-pale-blue": "#b9dce7",
    "ssm-middle-blue": "#6dcae6",
    "ssm-intense-purple": "#a998d4",
    "ssm-light": "#efefef",
    "ssmv2-sand": "#decfc0",
    "ssmv2-golden": "#ffca74",
    "ssmv2-steel": "#5e7289",
    "ssmv2-grass": "#8abf69",
    "ssmv2-nogal": "#af9a9a",
    "ssmv2-turquoise": "#7ee2e2",
    "ssmv2-purple": "#ac65fb",
    "ssmv2-aqua": "#16d4f6",
    "ssmv2-pink": "#e27ecb",
    "ssmv2-sunrise": "#fa914f",
    "ssmv2-candy": "#f6a8a7",
    "ssmv2-coral": "#f47e6f",
}


class Evaluation(SesameModel):
    """An evaluation. Different endpoints return different identifier/title
    fields (`list`/`detail` use `id`/`title`; `my_evaluations` uses
    `evaluationId`/`evaluationTitle`), so every field is optional and the rest
    pass through via `model_extra` — mirroring the TS SDK's non-validating cast."""

    id: str | None = None
    evaluation_id: str | None = None
    title: str | None = None
    evaluation_title: str | None = None
    form_title: str | None = None
    form_type: str | None = None
    evaluation_type: str | None = None
    type: str | None = None
    publish_type: str | None = None
    status: str | None = None


class EvaluationResults(SesameModel):
    evaluation_id: str | None = None
    total_answers: int = 0
    answers: list[dict[str, Any]] = Field(default_factory=list)


class Form(SesameModel):
    """A form (the questionnaire behind an evaluation), mirroring the API's `FormView`."""

    id: str | None = None
    company_id: str | None = None
    title: str | None = None
    sub_title: str | None = None
    description: str | None = None
    type: str | None = None
    status: str | None = None
    form_name: str | None = None
    questions: list[dict[str, Any]] | None = None
    blocks: list[dict[str, Any]] | None = None
    show_score: bool | None = None
    score_max: float | None = None
    is_evaluator: bool | None = None
    evaluations: bool | None = None
    weighting_active: bool | None = None
    weighting_mode: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class FormType(SesameModel):
    """A form type entry from the form-types catalog."""

    type: str | None = None


class Block(SesameModel):
    """A question block within a form/evaluation."""

    id: str | None = None
    title: str | None = None
    description: str | None = None
    order: int | None = None
    score_max: float | None = None
    sub_blocks: list[dict[str, Any]] | None = None


class Question(SesameModel):
    """A poll/form question. `type` is one of check, check_kq, faces, float,
    organization_chart, radio, radio_kq, range, ranking, stars, text."""

    id: str | None = None
    name: str | None = None
    type: str | None = None
    order: int | None = None
    options: list[Any] | None = None
    required: bool | None = None
    block: str | None = None
    sub_block_id: str | None = None
    tags: list[Any] | None = None
    score_max: float | None = None
    created_at: str | None = None
    updated_at: str | None = None


class QuestionOption(SesameModel):
    """A choice option of a question. For organization-chart options `color` is a
    palette KEY (see `ORG_CHART_COLORS`)."""

    id: str | None = None
    option: str | None = None
    order: int | None = None
    color: str | None = None
    score: float | None = None
    # Knockout flag (disqualifying answer).
    knockout: bool | None = None
    # Nested question (present on single-item reads).
    question: Question | None = None


class Assignee(SesameModel):
    """An employee/entity assigned to an evaluation or poll (loose shape)."""

    id: str | None = None
    employee_id: str | None = None
    name: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None


class EmployeeEvaluationForm(SesameModel):
    """A form as returned to the responding employee, with that employee's own
    answers inlined on each question (`questions[].answer`). Mirrors the API's
    `FormWithFormAnswersView`."""

    id: str | None = None
    company_id: str | None = None
    title: str | None = None
    description: str | None = None
    form_name: str | None = None
    type: str | None = None
    status: str | None = None
    entity_reference_evaluation_id: str | None = None
    anonymous: bool | None = None
    # ISO timestamp of when the employee answered, or None if not answered yet.
    answered_at: str | None = None
    is_evaluator: bool | None = None
    show_score: bool | None = None
    questions: list[dict[str, Any]] | None = None
    blocks: list[dict[str, Any]] | None = None
    sub_blocks: list[dict[str, Any]] | None = None
    employee: dict[str, Any] | None = None
    start_date: str | None = None
    end_date: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


def _given(values: dict[str, Any]) -> dict[str, Any]:
    """Drop the arguments left at None ("not given", like TS `undefined`) at the
    top level only; nested values supplied by the caller go out verbatim."""
    return {key: value for key, value in values.items() if value is not None}


def _pagination(limit: int | None, page: int | None, default_limit: int) -> dict[str, Any]:
    return {"limit": limit if limit is not None else default_limit, "page": page if page is not None else 1}


class EvaluationsModule:
    """Performance evaluations and polls — evaluations, forms, blocks, questions,
    options, assignees, results and the employee's own answers."""

    def __init__(self, http: HttpClient, config: ResolvedConfig) -> None:
        self._http = http
        self._config = config

    # --- Evaluations ---

    def list(
        self,
        *,
        form_type: str | None = None,
        publish_type: str | None = None,
        limit: int | None = None,
    ) -> builtins.list[Evaluation]:
        """List all evaluations with optional filters by form type or publish status."""
        data = self._http.get_data(
            f"{_POLL}/evaluations",
            {
                "limit": limit if limit is not None else 20,
                "formType": form_type,
                "publishType": publish_type,
            },
        )
        return [Evaluation.model_validate(item) for item in data]

    def detail(self, evaluation_id: str) -> Evaluation:
        """Get evaluation details by ID."""
        data = self._http.get_data(f"{_POLL}/evaluations/{evaluation_id}")
        return Evaluation.model_validate(data)

    def create_evaluation(
        self,
        *,
        form_id: str,
        evaluation_type: str,
        title: str | None = None,
        description: str | None = None,
        anonymous: bool | None = None,
        publish_type: str | None = None,
        schedule_type: str | None = None,
        show_results: bool | None = None,
    ) -> Evaluation:
        """Create an evaluation (`evaluation_type="evaluation"`) or poll
        (`"poll"`) from a form. Defaults: empty title, null description, not
        anonymous, `draft`, `manual`; `showResults` is only sent when given. The
        server injects the company and author from the session."""
        body: dict[str, Any] = {
            "formId": form_id,
            "evaluationType": evaluation_type,
            "title": title if title is not None else "",
            "description": description,
            "anonymous": anonymous if anonymous is not None else False,
            "publishType": publish_type if publish_type is not None else "draft",
            "scheduleType": schedule_type if schedule_type is not None else "manual",
        }
        if show_results is not None:
            body["showResults"] = show_results
        data = self._http.post_data(f"{_POLL}/evaluations", body, drop_none=False)
        return Evaluation.model_validate(data)

    def update_evaluation(
        self,
        evaluation_id: str,
        *,
        title: str | None = None,
        description: str | None = None,
        anonymous: bool | None = None,
        form_id: str | None = None,
        publish_type: str | None = None,
        schedule_type: str | None = None,
        show_results: bool | None = None,
    ) -> Evaluation:
        """Update an evaluation/poll and return it.

        Full replacement (PUT): every field you omit is reset to its default
        server-side (title `''`, description/form `null`, `draft`, `manual`,
        showResults `false`), so send the fields you want to keep, including the
        current `publish_type` and `schedule_type`."""
        data = self._http.put_data(
            f"{_POLL}/evaluations/{evaluation_id}",
            {
                "title": title if title is not None else "",
                "description": description,
                "anonymous": anonymous if anonymous is not None else False,
                "formId": form_id,
                "publishType": publish_type if publish_type is not None else "draft",
                "scheduleType": schedule_type if schedule_type is not None else "manual",
                "showResults": show_results if show_results is not None else False,
            },
            drop_none=False,
        )
        return Evaluation.model_validate(data)

    def update_schedule(
        self,
        evaluation_id: str,
        *,
        recurrence: dict[str, Any] | None = UNSET,
        one_time: dict[str, Any] | None = UNSET,
    ) -> None:
        """Configure the scheduling of an evaluation/poll: recurring sends
        (`recurrence`) and/or a one-off send (`one_time`), both optional and
        independent. Omit one to leave it out of the request, pass None to send
        it as null. The dicts use the API's keys (`type`, `cancelNextShipments`,
        `start: {weekDay, monthDay, month, hour}`, `end: {days, hour}` /
        `start: {date, hour}`) and go out verbatim. Dates/times are in the
        authenticated employee's timezone."""
        self._http.put(
            f"{_POLL}/evaluations/{evaluation_id}/scheduled",
            {"scheduled": omit_unset({"recurrence": recurrence, "one_time": one_time})},
            drop_none=False,
        )

    def duplicate(
        self,
        evaluation_id: str,
        *,
        companies: builtins.list[str] | None = None,
        fields: builtins.list[str] | None = None,
    ) -> Evaluation:
        """Duplicate an evaluation into one or more companies (default: the
        configured company) and return the copy. `fields` picks what to carry
        over (title, description, supervisor, supervisors, assignedEmployees,
        questionnaire, anonymous, showResults). Standard evaluations honor
        `supervisor`; 360° / NineBox honor `supervisors`."""
        body: dict[str, Any] = {"companies": companies if companies is not None else [self._config.company_id]}
        if fields is not None:
            body["fields"] = fields
        data = self._http.post_data(f"{_POLL}/evaluations/evaluations-copy/{evaluation_id}", body)
        return Evaluation.model_validate(data)

    def update_publish_type(self, evaluation_id: str, publish_type: str) -> None:
        """Change the publish state of an evaluation/poll (`active`, `draft`,
        `inactive` or `schedule`). Activating enforces server-side preconditions."""
        self._http.put(f"{_POLL}/evaluations/publish-types/{evaluation_id}", {"publishType": publish_type})

    def cancel_next_shipment(self, evaluation_id: str) -> None:
        """Cancel the next scheduled send of a programmed evaluation/poll by moving
        it back to `draft` (a thin wrapper over `update_publish_type`)."""
        self.update_publish_type(evaluation_id, "draft")

    def send_reminder(self, evaluation_id: str) -> None:
        """Remind the assignees of an active evaluation/poll who have not answered
        yet. Returns once the server has queued the job."""
        self._http.post(
            f"{_POLL}/entity-reference-evaluations/entities-pending-to-answer/{evaluation_id}",
            {},
        )

    # --- Forms ---

    def create_form(self, *, type: str, title: str | None = None, description: str | None = None) -> Form:
        """Create an empty form. `type` (standard, work_environment, degree_360,
        nine_box, ...) is not validated server-side. The server adds one default
        (empty) block; questions are added afterwards."""
        data = self._http.post_data(
            f"{_POLL}/forms",
            {
                "type": type,
                "title": title if title is not None else "",
                "description": description if description is not None else "",
            },
        )
        return Form.model_validate(data)

    def forms(
        self,
        *,
        title: str | None = None,
        type: str | None = None,
        limit: int | None = None,
        page: int | None = None,
    ) -> builtins.list[Form]:
        """List forms with optional filters by title (partial match) or type."""
        query = _pagination(limit, page, 20)
        if title:
            query["title[contains]"] = title
        if type:
            query["type[in][]"] = type
        data = self._http.get_data(f"{_POLL}/forms", query)
        return [Form.model_validate(item) for item in data]

    def default_forms(
        self,
        *,
        company_id: str | None = None,
        limit: int | None = None,
        page: int | None = None,
    ) -> builtins.list[Form]:
        """List the default (template) forms available for a company (default: the
        configured one), filtered by its active legislation."""
        company = company_id if company_id is not None else self._config.company_id
        data = self._http.get_data(
            f"{_POLL}/forms/companies/{company}/default-forms",
            _pagination(limit, page, 300),
        )
        return [Form.model_validate(item) for item in data]

    def form(self, form_id: str) -> Form:
        """Get form details by ID (the questionnaire, its blocks and questions)."""
        data = self._http.get_data(f"{_POLL}/forms/{form_id}")
        return Form.model_validate(data)

    def form_types(self) -> builtins.list[FormType]:
        """Get the catalog of form types used across the company's evaluations."""
        data = self._http.get_data(f"{_POLL}/forms/companies/form-types")
        return [FormType.model_validate(item) for item in data]

    def form_evaluations(self, form_id: str) -> Evaluation | builtins.list[Any]:
        """Get the evaluation linked to a form. The API answers with an empty list
        when the form has no evaluation attached; that list is returned as is."""
        data = self._http.get_data(f"{_POLL}/forms/{form_id}/evaluations")
        return Evaluation.model_validate(data) if isinstance(data, dict) else data

    # --- Assignees ---

    def assigned_employees(
        self, evaluation_id: str, *, limit: int | None = None, page: int | None = None
    ) -> builtins.list[Assignee]:
        """List the employees assigned to answer a poll/evaluation."""
        data = self._http.get_data(
            f"{_POLL}/entity-reference-evaluations/evaluations/{evaluation_id}/assigned-evaluation",
            _pagination(limit, page, 20),
        )
        return [Assignee.model_validate(item) for item in data]

    def evaluated_employees(
        self, evaluation_id: str, *, limit: int | None = None, page: int | None = None
    ) -> builtins.list[Assignee]:
        """List the employees being evaluated in an evaluation."""
        data = self._http.get_data(
            f"{_POLL}/employees-evaluated/{evaluation_id}/employees",
            _pagination(limit, page, 20),
        )
        return [Assignee.model_validate(item) for item in data]

    def evaluators(
        self, evaluation_id: str, *, limit: int | None = None, page: int | None = None
    ) -> builtins.list[Assignee]:
        """List the evaluators assigned to an evaluation."""
        data = self._http.get_data(
            f"{_POLL}/evaluators-group/{evaluation_id}/employees",
            _pagination(limit, page, 20),
        )
        return [Assignee.model_validate(item) for item in data]

    # --- Blocks ---

    def blocks(self, form_id: str, *, limit: int | None = None, page: int | None = None) -> builtins.list[Block]:
        """List the question blocks of a form (each with its questions)."""
        data = self._http.get_data(f"{_POLL}/blocks/forms/{form_id}", _pagination(limit, page, 100))
        return [Block.model_validate(item) for item in data]

    def create_block(
        self,
        form_id: str,
        *,
        title: str | None = None,
        description: str | None = None,
        order: int | None = None,
    ) -> dict[str, Any]:
        """Create a question block in a form. Returns `{"id": ...}`."""
        return self._http.post_data(
            f"{_POLL}/blocks/forms/{form_id}",
            _given({"title": title, "description": description, "order": order}),
        )

    def block(self, block_id: str) -> Block:
        """Get a question block by ID (title, description, order, sub-blocks)."""
        data = self._http.get_data(f"{_POLL}/blocks/{block_id}")
        return Block.model_validate(data)

    def update_block(
        self,
        block_id: str,
        *,
        title: str | None = None,
        description: str | None = None,
        order: int | None = None,
    ) -> dict[str, Any]:
        """Update a question block. Returns `{"id": ...}`."""
        return self._http.put_data(
            f"{_POLL}/blocks/{block_id}",
            _given({"title": title, "description": description, "order": order}),
        )

    def delete_block(self, block_id: str) -> None:
        """Delete a question block by ID."""
        self._http.delete(f"{_POLL}/blocks/{block_id}")

    def create_sub_block(
        self,
        block_id: str,
        *,
        title: str | None = None,
        description: str | None = None,
        order: int | None = None,
    ) -> dict[str, Any]:
        """Create a sub-block inside a block. Returns `{"id": ...}`."""
        return self._http.post_data(
            f"{_POLL}/sub-blocks/blocks/{block_id}",
            _given({"title": title, "description": description, "order": order}),
        )

    def update_sub_block(
        self,
        sub_block_id: str,
        *,
        title: str | None = None,
        description: str | None = None,
        order: int | None = None,
    ) -> dict[str, Any]:
        """Update a sub-block. Returns `{"id": ...}`."""
        return self._http.put_data(
            f"{_POLL}/sub-blocks/{sub_block_id}",
            _given({"title": title, "description": description, "order": order}),
        )

    def delete_sub_block(self, sub_block_id: str) -> None:
        """Delete a sub-block by ID."""
        self._http.delete(f"{_POLL}/sub-blocks/{sub_block_id}")

    # --- Questions ---

    def create_question(
        self,
        poll_id: str,
        *,
        name: str,
        type: str,
        options: builtins.list[Any] | None = None,
        order: int | None = None,
    ) -> Question:
        """Create a question in a poll/form. `options` goes out verbatim."""
        data = self._http.post_data(
            f"{_V3}/polls/{poll_id}/questions",
            _given({"name": name, "type": type, "options": options, "order": order}),
            drop_none=False,
        )
        return Question.model_validate(data)

    def question(self, question_id: str) -> Question:
        """Get a question by ID."""
        data = self._http.get_data(f"{_V3}/questions/{question_id}")
        return Question.model_validate(data)

    def update_question(
        self,
        question_id: str,
        *,
        name: str | None = None,
        type: str | None = None,
        order: int | None = None,
        options: builtins.list[Any] | None = None,
        required: bool | None = None,
        block: str | None = None,
        sub_block_id: str | None = None,
    ) -> Question:
        """Update a question. `block` is the target block ID (the API key is
        `block`, not `blockId`)."""
        data = self._http.put_data(
            f"{_V3}/questions/{question_id}",
            _given(
                {
                    "name": name,
                    "type": type,
                    "order": order,
                    "options": options,
                    "required": required,
                    "block": block,
                    "subBlockId": sub_block_id,
                }
            ),
            drop_none=False,
        )
        return Question.model_validate(data)

    def delete_question(self, question_id: str) -> None:
        """Delete a question by ID."""
        self._http.delete(f"{_V3}/questions/{question_id}")

    def duplicate_question(self, evaluation_id: str, question_id: str) -> Question:
        """Duplicate a question within an evaluation. Returns the created question."""
        data = self._http.post_data(f"{_POLL}/questions/evaluations/{evaluation_id}/duplicate/{question_id}")
        return Question.model_validate(data)

    # --- Question options ---

    def question_options(self, question_id: str) -> builtins.list[QuestionOption]:
        """List the options of a question."""
        data = self._http.get_data(f"{_V3}/questions/{question_id}/question-options")
        return [QuestionOption.model_validate(item) for item in data]

    def create_question_option(
        self,
        question_id: str,
        *,
        option: str | None = None,
        order: int | None = None,
        color: str | None = None,
        score: float | None = None,
        knockout: bool | None = None,
    ) -> QuestionOption:
        """Create an option for a question. For organization-chart options `color`
        is a palette KEY from `ORG_CHART_COLORS`, not a hex value."""
        data = self._http.post_data(
            f"{_V3}/questions/{question_id}/question-options",
            _given({"option": option, "order": order, "color": color, "score": score, "knockout": knockout}),
        )
        return QuestionOption.model_validate(data)

    def question_option(self, question_option_id: str) -> QuestionOption:
        """Get a question option by ID."""
        data = self._http.get_data(f"{_V3}/question-options/{question_option_id}")
        return QuestionOption.model_validate(data)

    def update_question_option(
        self,
        question_option_id: str,
        *,
        option: str | None = None,
        order: int | None = None,
        color: str | None = None,
        score: float | None = None,
        knockout: bool | None = None,
    ) -> QuestionOption:
        """Update a question option."""
        data = self._http.put_data(
            f"{_V3}/question-options/{question_option_id}",
            _given({"option": option, "order": order, "color": color, "score": score, "knockout": knockout}),
        )
        return QuestionOption.model_validate(data)

    def delete_question_option(self, question_option_id: str) -> None:
        """Delete a question option by ID."""
        self._http.delete(f"{_V3}/question-options/{question_option_id}")

    # --- Results and answers ---

    def results(self, evaluation_id: str) -> EvaluationResults:
        """Get aggregated results/answers for an evaluation."""
        data = self._http.get_data(f"{_POLL}/form-answers/evaluations-results/{evaluation_id}")
        return EvaluationResults.model_validate(data)

    def my_evaluations(self, *, search: str | None = None, limit: int | None = None) -> builtins.list[Evaluation]:
        """Get evaluations assigned to the authenticated employee."""
        data = self._http.get_data(
            f"{_POLL}/evaluations/employees-all-forms",
            {
                "limit": limit if limit is not None else 20,
                "orderType": "desc",
                "publishType": "active",
                "search": search,
            },
        )
        return [Evaluation.model_validate(item) for item in data]

    def pending(self) -> builtins.list[Evaluation]:
        """Get evaluations pending the authenticated employee's response."""
        data = self._http.get_data(f"{_POLL}/entity-reference-evaluations")
        return [Evaluation.model_validate(item) for item in data]

    def employee_answers(
        self, employee_id: str, entity_reference_evaluation_id: str
    ) -> builtins.list[EmployeeEvaluationForm]:
        """Get the questionnaire an employee received for an assignment, with the
        employee's own answers inlined on each question (`questions[].answer`).
        Usually one form; 360° / NineBox evaluations may return several."""
        data = self._http.get_data(
            f"{_POLL}/evaluations/employees/{employee_id}",
            {"entityReferenceEvaluationId": entity_reference_evaluation_id},
        )
        return [EmployeeEvaluationForm.model_validate(item) for item in data]

    def submit_employee_answers(
        self,
        entity_reference_evaluation_id: str,
        *,
        answers: builtins.list[dict[str, Any]],
        form_answer_status: str | None = None,
    ) -> None:
        """Submit the authenticated employee's answers to an assignment. Each
        answer is `{"questionId", "questionOptionIds"?, "answer"?}` and goes out
        verbatim (`"answer": None` is sent as null). `form_answer_status` defaults
        to `completed` (final submit); `incomplete` saves progress."""
        self._http.post(
            f"{_POLL}/form-answers/employee-evaluation/{entity_reference_evaluation_id}",
            {
                "answers": answers,
                "formAnswerStatus": form_answer_status if form_answer_status is not None else "completed",
            },
            drop_none=False,
        )
