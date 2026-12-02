from __future__ import annotations

from typing import IO, Any, Dict, List, Union

from pydantic import BaseModel, Field, TypeAdapter

from .._base import SesameModel
from .._unset import UNSET, omit_unset
from ..config import ResolvedConfig
from ..http import HttpClient
from ..types import Paginated

FileContent = Union[bytes, IO[bytes]]

# Record<string, boolean>: which application-form fields a vacancy asks for.
VacancyFormFields = Dict[str, bool]


class VacancyTaxonomy(SesameModel):
    id: str | None = None
    company_id: str | None = None
    name: str | None = None
    created_at: str | None = None


class VacancyEmployeeView(SesameModel):
    id: str | None = None
    code: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    second_last_name: str | None = None
    image_profile_url: str | None = Field(None, alias="imageProfileURL")
    organization_chart_manager: str | None = None
    status: str | None = None
    user_email: str | None = None
    work_status: str | None = None
    work_check_type_color: str | None = None
    work_check_type_icon: str | None = None
    work_check_type_name: str | None = None


class EmployeeSmall(SesameModel):
    id: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    image_profile_url: str | None = Field(None, alias="imageProfileURL")


class VacancyLastComment(SesameModel):
    id: str | None = None
    comment: str | None = None
    comment_author: EmployeeSmall | None = None
    thread_id: str | None = None
    entity_reference_id: str | None = None
    entity_reference_type: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    deleted_at: str | None = None


class VacancyAvatar(SesameModel):
    type: str | None = None
    value: str | None = None
    color: str | None = None


class Vacancy(SesameModel):
    id: str | None = None
    company_id: str | None = None
    name: str | None = None
    description: str | None = None
    contract_type: str | None = None
    experience: str | None = None
    created_by_id: str | None = None
    status: str | None = None
    opened_at: str | None = None
    employee_follow_count: int | None = None
    candidate_count: int | None = None
    candidate_new_count: int | None = None
    created_at: str | None = None
    updated_at: str | None = None
    public: bool | None = None
    address_country: str | None = None
    address_city: str | None = None
    address_state: str | None = None
    address_zip: str | None = None
    address_line1: str | None = None
    salary_range: str | None = None
    salary_benefits: str | None = None
    hide_salary: bool | None = None
    expected_education: str | None = None
    expected_experience: str | None = None
    desired_job_skills: str | None = None
    required_job_skills: str | None = None
    modality: str | None = None
    location_vacancy: str | None = None
    schedule_type: VacancyTaxonomy | None = None
    category: VacancyTaxonomy | None = None
    managers: int | None = None
    managers_notification: List[Any] | None = None
    number_of_notifications: int | None = None
    number_of_vacancies: int | None = None
    total_positions: int | None = None
    available_positions: int | None = None
    contract_type_infojobs: str | None = None
    schedule_type_info_jobs: str | None = None
    is_infojobs: bool | None = None
    info_jobs_public: bool | None = None
    infojobs_vacancy_id: str | None = None
    infojob_profile: List[Any] | None = None
    indeed_public: bool | None = None
    linked_in_public: bool | None = None
    linked_in_company_id: str | None = None
    linked_in_company_name: str | None = None
    multiposting_public: bool | None = None
    published_portals: List[str] | None = None
    disabled_integrations: List[str] | None = None
    evaluation_id: str | None = None
    job_industry_id: str | None = None
    job_subindustry_id: str | None = None
    level_id: str | None = None
    job_start_date: str | None = None
    is_internal: bool | None = None
    is_favorite: bool | None = None
    employee_applied: bool | None = None
    ai_automatic_analysis: bool | None = None
    ai_analysis_prompt: str | None = None
    status_validation_ai: str | None = Field(None, alias="statusValidationAI")
    blocked_by_validation_ai: bool | None = Field(None, alias="blockedByValidationAI")
    thread_id: str | None = None
    num_comments: int | None = None
    last_comment: VacancyLastComment | None = None
    primary_view: VacancyEmployeeView | None = None
    secondary_view: List[VacancyEmployeeView] | None = None
    office_ids: List[str] | None = None
    department_ids: List[str] | None = None
    vacancy_url: str | None = None
    image: str | None = None
    avatar: VacancyAvatar | None = None
    form_fields: Dict[str, bool] | None = None


class VacancyTotals(SesameModel):
    total: int = 0
    open: int = 0
    closed: int = 0
    draft: int = 0


class Candidate(SesameModel):
    id: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None


class VacancyPortal(SesameModel):
    """A portal to publish a vacancy on (input of `publish_vacancy`)."""

    name: str | None = None
    is_actived: bool | None = None
    config: Dict[str, Any] | None = None


class VacancyPortalStatus(SesameModel):
    name: str | None = None
    label: str | None = None
    icon: str | None = None
    status: str | None = None
    category: str | None = None
    is_actived: bool | None = None
    config: Dict[str, Any] | None = None
    description: str | None = None
    published_vacancies_count: int | None = None


class VacancyVerification(SesameModel):
    id: str | None = None
    company_id: str | None = None
    vacancy_id: str | None = None
    name: str | None = None
    verification_status: str | None = None
    ai_score: float | None = None
    comment_ia: str | None = Field(None, alias="commentIA")
    verified_by: str | None = None
    verified_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class CandidatePipelineStatus(SesameModel):
    id: str | None = None
    name: str | None = None
    order: int | None = None
    count: int | None = None


# Record<string, CandidatePipelineStatus[]>: pipeline statuses grouped by category.
CandidatePipeline = Dict[str, List[CandidatePipelineStatus]]

_candidate_pipeline_adapter: TypeAdapter[CandidatePipeline] = TypeAdapter(CandidatePipeline)


class VacancyCategory(SesameModel):
    id: str | None = None
    name: str | None = None


class CandidateStatus(SesameModel):
    id: str | None = None
    name: str | None = None


class CandidateSourceType(SesameModel):
    value: str | None = None


class CandidateDetail(SesameModel):
    id: str | None = None
    company_id: str | None = None
    vacancy_id: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    phone: str | None = None
    type: str | None = None
    status_id: str | None = None
    status: CandidateStatus | None = None
    linked_in_url: str | None = Field(None, alias="linkedInURL")
    desired_salary: str | None = None
    start_work_date: str | None = None
    evaluation: float | None = None
    web: str | None = None
    location: str | None = None
    address: str | None = None
    has_document: bool | None = None
    comment: str | None = None
    applied_at: str | None = None
    image_profile_url: str | None = Field(None, alias="imageProfileURL")
    employee_id: str | None = None
    ai_score: str | None = None
    viewed: bool | None = None
    average: float | None = None
    tags: List[str] | None = None
    gender: str | None = None
    is_archived: bool | None = None
    is_promoted: bool | None = None
    source_type: CandidateSourceType | None = None
    accept_pool: bool | None = None
    check_policy_privacy: bool | None = None
    created_at: str | None = None
    updated_at: str | None = None


class CandidateHistoryEntry(SesameModel):
    id: str | None = None
    event_type: str | None = None
    employee: EmployeeSmall | None = None
    json_data: Dict[str, Any] | None = None
    created_at: str | None = None


class CandidateReview(SesameModel):
    id: str | None = None
    employee: EmployeeSmall | None = None
    rating: float | None = None
    comment: str | None = None
    date: str | None = None


class CandidateReviewsResult(SesameModel):
    id: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    reviews: List[CandidateReview] | None = None
    evaluation: float | None = None
    ai_score: str | None = None
    average: float | None = None


class CommentAuthor(SesameModel):
    id: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    image_profile_url: str | None = Field(None, alias="imageProfileURL")
    type: str | None = None


class VacancyComment(SesameModel):
    id: str | None = None
    author: CommentAuthor | None = None
    comment: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class VacancyManager(SesameModel):
    id: str | None = None
    employee: EmployeeSmall | None = None
    role: str | None = None
    role_type: str | None = None
    department_name: str | None = None


def _plain(value: Any) -> Any:
    """Turn model inputs (VacancyAvatar, VacancyPortal, CandidatePipelineStatus…)
    into the camelCase JSON the API expects; dicts and scalars pass through."""
    if isinstance(value, BaseModel):
        return value.model_dump(by_alias=True, exclude_unset=True)
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _body(values: dict[str, Any]) -> dict[str, Any]:
    """JSON body like the TS `params` object: UNSET keys are left out (JS
    `undefined`), an explicit None goes out as `null`."""
    return {key: _plain(value) for key, value in omit_unset(values).items()}


# Fields of the current candidate `update_candidate` carries over into its
# full-object PUT, in the TS SDK's order (`companyId` comes from the config).
_CANDIDATE_CARRY_OVER = (
    "firstName",
    "lastName",
    "email",
    "phone",
    "type",
    "vacancyId",
    "statusId",
    "linkedInURL",
    "desiredSalary",
    "startWorkDate",
    "web",
    "location",
    "address",
    "comment",
    "gender",
)


class RecruitmentModule:
    """Recruitment — list vacancies, view totals, and browse candidates.

    Mutations take keyword arguments in place of the TS `*Params` objects. An
    argument left out is not sent; passing None sends JSON `null` (as a TS
    caller passing `null`).
    """

    def __init__(self, http: HttpClient, config: ResolvedConfig) -> None:
        self._http = http
        self._config = config

    def vacancies(
        self,
        *,
        status: str | None = None,
        search: str | None = None,
        limit: int | None = None,
        page: int | None = None,
    ) -> Paginated[Vacancy]:
        """List vacancies (paginated). Filter by status or search by name."""
        params: dict[str, Any] = {
            "limit": limit if limit is not None else 20,
            "page": page if page is not None else 1,
            "status": status,
        }
        if search:
            params["name[contains]"] = search
        params["orderBy"] = "createdAt desc"
        response = self._http.get(f"/api/v3/companies/{self._config.company_id}/vacancies", params)
        return Paginated[Vacancy].model_validate(response)

    def totals(self) -> VacancyTotals:
        """Get vacancy count totals (total, open, closed, draft)."""
        data = self._http.get_data("/api/v3/vacancies-totals")
        return VacancyTotals.model_validate(data)

    def vacancy(self, vacancy_id: str) -> Vacancy:
        """Get vacancy details by ID."""
        data = self._http.get_data(f"/api/v3/vacancies/{vacancy_id}")
        return Vacancy.model_validate(data)

    def candidates(
        self,
        vacancy_id: str,
        *,
        search: str | None = None,
        limit: int | None = None,
        page: int | None = None,
    ) -> Paginated[Candidate]:
        """List candidates for a specific vacancy (paginated)."""
        params: dict[str, Any] = {
            "vacancyId": vacancy_id,
            "limit": limit if limit is not None else 20,
            "page": page if page is not None else 1,
        }
        if search:
            params["search"] = search
        params["orderBy"] = "createdAt desc"
        response = self._http.get(f"/api/v3/companies/{self._config.company_id}/candidates", params)
        return Paginated[Candidate].model_validate(response)

    def candidate(self, candidate_id: str) -> CandidateDetail:
        """Get full candidate detail by ID."""
        data = self._http.get_data(f"/private/recruitment/v1/candidates/{candidate_id}")
        return CandidateDetail.model_validate(data)

    def candidate_history(
        self, candidate_id: str, *, limit: int | None = None, page: int | None = None
    ) -> Paginated[CandidateHistoryEntry]:
        """List candidate activity history (paginated)."""
        response = self._http.get(
            f"/api/v3/candidate/{candidate_id}/candidate-history",
            {"limit": limit if limit is not None else 20, "page": page if page is not None else 1},
        )
        return Paginated[CandidateHistoryEntry].model_validate(response)

    def candidate_reviews(self, candidate_id: str) -> CandidateReviewsResult:
        """Get reviews (recruiter ratings and comments) for a candidate."""
        data = self._http.get_data(f"/private/recruitment/v1/candidates-review/candidates/{candidate_id}")
        return CandidateReviewsResult.model_validate(data)

    def vacancy_comments(
        self, vacancy_id: str, *, limit: int | None = None, page: int | None = None
    ) -> Paginated[VacancyComment]:
        """List internal comments on a vacancy (paginated)."""
        response = self._http.get(
            f"/private/recruitment/v1/vacancies/{vacancy_id}/comments",
            {"limit": limit if limit is not None else 20, "page": page if page is not None else 1},
        )
        return Paginated[VacancyComment].model_validate(response)

    def vacancy_managers(
        self, vacancy_id: str, *, limit: int | None = None, page: int | None = None
    ) -> Paginated[VacancyManager]:
        """List managers and followers assigned to a vacancy (paginated)."""
        response = self._http.get(
            f"/private/recruitment/v1/vacancy-managers/{vacancy_id}",
            {"limit": limit if limit is not None else 20, "page": page if page is not None else 1},
        )
        return Paginated[VacancyManager].model_validate(response)

    def create_vacancy(
        self,
        *,
        name: str,
        candidate_status: CandidatePipeline | dict[str, Any],
        description: str = UNSET,
        department_ids: List[str] = UNSET,
        office_ids: List[str] = UNSET,
        form_fields: VacancyFormFields = UNSET,
        category: str = UNSET,
        schedule_type: str = UNSET,
        city: str = UNSET,
        country: str = UNSET,
        modality: str = UNSET,
        experience: str = UNSET,
        expected_education: str = UNSET,
        expected_experience: str = UNSET,
        salary_range: str = UNSET,
        number_of_vacancies: int = UNSET,
        total_positions: int = UNSET,
        job_start_date: str = UNSET,
        avatar: VacancyAvatar | dict[str, Any] = UNSET,
        address_city: str = UNSET,
        address_line1: str = UNSET,
        address_state: str = UNSET,
        address_zip: str = UNSET,
        address_country: str = UNSET,
        contract_type_infojobs: str = UNSET,
        evaluation_id: str = UNSET,
    ) -> dict[str, Any]:
        """Create a new vacancy in draft status. Returns the new vacancy ID (`{"id": ...}`)."""
        body = _body(
            {
                "name": name,
                "candidateStatus": candidate_status,
                "description": description,
                "departmentIds": department_ids,
                "officeIds": office_ids,
                "formFields": form_fields,
                "category": category,
                "scheduleType": schedule_type,
                "city": city,
                "country": country,
                "modality": modality,
                "experience": experience,
                "expectedEducation": expected_education,
                "expectedExperience": expected_experience,
                "salaryRange": salary_range,
                "numberOfVacancies": number_of_vacancies,
                "totalPositions": total_positions,
                "jobStartDate": job_start_date,
                "avatar": avatar,
                "addressCity": address_city,
                "addressLine1": address_line1,
                "addressState": address_state,
                "addressZip": address_zip,
                "addressCountry": address_country,
                "contractTypeInfojobs": contract_type_infojobs,
                "evaluationId": evaluation_id,
            }
        )
        return self._http.post_data("/private/recruitment/v1/vacancies", body, drop_none=False)

    def update_vacancy(
        self,
        vacancy_id: str,
        *,
        candidate_status: CandidatePipeline | dict[str, Any],
        name: str = UNSET,
        description: str = UNSET,
        department_ids: List[str] = UNSET,
        office_ids: List[str] = UNSET,
        form_fields: VacancyFormFields = UNSET,
        category: str = UNSET,
        schedule_type: str = UNSET,
        city: str = UNSET,
        country: str = UNSET,
        modality: str = UNSET,
        experience: str = UNSET,
        expected_education: str = UNSET,
        expected_experience: str = UNSET,
        salary_range: str = UNSET,
        number_of_vacancies: int = UNSET,
        total_positions: int = UNSET,
        job_start_date: str = UNSET,
        avatar: VacancyAvatar | dict[str, Any] = UNSET,
        address_city: str = UNSET,
        address_line1: str = UNSET,
        address_state: str = UNSET,
        address_zip: str = UNSET,
        address_country: str = UNSET,
        contract_type_infojobs: str = UNSET,
        evaluation_id: str = UNSET,
    ) -> None:
        """Update vacancy data. `candidate_status` is required by the API on every update."""
        body = _body(
            {
                "candidateStatus": candidate_status,
                "name": name,
                "description": description,
                "departmentIds": department_ids,
                "officeIds": office_ids,
                "formFields": form_fields,
                "category": category,
                "scheduleType": schedule_type,
                "city": city,
                "country": country,
                "modality": modality,
                "experience": experience,
                "expectedEducation": expected_education,
                "expectedExperience": expected_experience,
                "salaryRange": salary_range,
                "numberOfVacancies": number_of_vacancies,
                "totalPositions": total_positions,
                "jobStartDate": job_start_date,
                "avatar": avatar,
                "addressCity": address_city,
                "addressLine1": address_line1,
                "addressState": address_state,
                "addressZip": address_zip,
                "addressCountry": address_country,
                "contractTypeInfojobs": contract_type_infojobs,
                "evaluationId": evaluation_id,
            }
        )
        self._http.put(f"/private/recruitment/v1/vacancies/{vacancy_id}", body, drop_none=False)

    def publish_vacancy(
        self, vacancy_id: str, portals: List[VacancyPortal | dict[str, Any]] | None = None
    ) -> None:
        """Publish vacancy. Without `portals` publishes only to the Sesame public portal.
        Pass portals explicitly to activate external integrations (indeed, infojobs, etc.)."""
        resolved = portals if portals is not None else [{"name": "sesame", "isActived": True}]
        self._http.post(
            f"/private/recruitment/v1/vacancies/{vacancy_id}/publish",
            {"portals": _plain(resolved)},
            drop_none=False,
        )

    def upload_vacancy_image(
        self, vacancy_id: str, image: FileContent, *, file_name: str | None = None
    ) -> None:
        """Upload or replace the vacancy cover image (PNG/JPG), sent as the `image`
        multipart part. `file_name` names the part (a TS `File` carries its own)."""
        part: Any = (file_name, image) if file_name is not None else image
        self._http.upload(f"/private/recruitment/v1/vacancies/{vacancy_id}/image", files={"image": part})

    def update_candidates_status(
        self, *, candidate_ids: List[str], new_status_id: str, notify: bool = UNSET
    ) -> None:
        """Move specific candidates to a new pipeline status."""
        self._http.put(
            "/private/recruitment/v1/candidates/change-status-for-candidates",
            _body({"candidateIds": candidate_ids, "newStatusId": new_status_id, "notify": notify}),
            drop_none=False,
        )

    def bulk_update_candidates_status(
        self, *, old_status_id: str, new_status_id: str, notify: bool = UNSET
    ) -> None:
        """Move ALL candidates currently in `old_status_id` to `new_status_id`."""
        self._http.put(
            "/private/recruitment/v1/candidates/bulk/change-status-for-candidates",
            _body({"oldStatusId": old_status_id, "newStatusId": new_status_id, "notify": notify}),
            drop_none=False,
        )

    def promote_candidate(self, candidate_id: str, company_id: str) -> None:
        """Promote a candidate to an internal employee in the given company."""
        self._http.put(
            f"/private/recruitment/v1/candidates/{candidate_id}/promote-internal",
            {"companyId": company_id},
            drop_none=False,
        )

    def add_candidate_review(self, *, candidate_id: str, rating: float, comment: str = UNSET) -> None:
        """Add a recruiter review (rating 1–5 + optional comment) to a candidate."""
        self._http.post(
            "/private/recruitment/v1/candidates-review",
            _body({"candidateId": candidate_id, "rating": rating, "comment": comment}),
            drop_none=False,
        )

    def add_vacancy_comment(self, vacancy_id: str, comment: str) -> None:
        """Post an internal comment on a vacancy."""
        self._http.post(
            f"/private/recruitment/v1/vacancies/{vacancy_id}/comments", {"comment": comment}, drop_none=False
        )

    def assign_vacancy_manager(self, *, employee_id: str, vacancy_id: str, role_type: str = UNSET) -> dict[str, Any]:
        """Assign an employee as manager or follower of a vacancy (`role_type`: 'primary' |
        'secondary'). Returns the new manager ID (`{"id": ...}`)."""
        return self._http.post_data(
            "/private/recruitment/v1/vacancy-managers",
            _body({"employeeId": employee_id, "vacancyId": vacancy_id, "roleType": role_type}),
            drop_none=False,
        )

    def candidate_statuses(self, vacancy_id: str) -> CandidatePipeline:
        """Get the candidate pipeline statuses for a vacancy, grouped by category with candidate counts."""
        data = self._http.get_data(f"/private/recruitment/v1/candidate-status/vacancies/{vacancy_id}")
        return _candidate_pipeline_adapter.validate_python(data)

    def create_candidate(
        self,
        *,
        first_name: str,
        last_name: str,
        type: str,
        email: str = UNSET,
        phone: str = UNSET,
        prefix: str = UNSET,
        vacancy_id: str = UNSET,
        status_id: str = UNSET,
        comment: str = UNSET,
        web: str = UNSET,
        linked_in_url: str = UNSET,
        desired_salary: str = UNSET,
        start_work_date: str = UNSET,
        location: str = UNSET,
        address: str = UNSET,
        applied_at: str = UNSET,
        gender: str = UNSET,
        referral_source: str = UNSET,
        referral_name: str = UNSET,
        accept_pool: bool = UNSET,
        check_policy_privacy: bool = UNSET,
    ) -> CandidateDetail:
        """Create a new candidate from the internal recruitment panel (`type`: 'new' |
        'qualified'). Returns the created candidate."""
        body = _body(
            {
                "firstName": first_name,
                "lastName": last_name,
                "type": type,
                "email": email,
                "phone": phone,
                "prefix": prefix,
                "vacancyId": vacancy_id,
                "statusId": status_id,
                "comment": comment,
                "web": web,
                "linkedInURL": linked_in_url,
                "desiredSalary": desired_salary,
                "startWorkDate": start_work_date,
                "location": location,
                "address": address,
                "appliedAt": applied_at,
                "gender": gender,
                "referralSource": referral_source,
                "referralName": referral_name,
                "acceptPool": accept_pool,
                "checkPolicyPrivacy": check_policy_privacy,
            }
        )
        data = self._http.post_data(f"/api/v3/companies/{self._config.company_id}/candidates", body, drop_none=False)
        return CandidateDetail.model_validate(data)

    def create_candidate_internal(
        self,
        *,
        vacancy_id: str,
        first_name: str,
        last_name: str,
        type: str,
        email: str,
        phone: str,
        prefix: str = UNSET,
        status_id: str = UNSET,
        employee_id: str = UNSET,
        comment: str = UNSET,
        web: str = UNSET,
        linked_in_url: str = UNSET,
        desired_salary: str = UNSET,
        start_work_date: str = UNSET,
        location: str = UNSET,
        address: str = UNSET,
        applied_at: str = UNSET,
        gender: str = UNSET,
        referral_source: str = UNSET,
        referral_name: str = UNSET,
        accept_pool: bool = UNSET,
        check_policy_privacy: bool = UNSET,
    ) -> dict[str, Any]:
        """Create a candidate from an internal vacancy application (employee self-apply flow).
        Returns the new candidate ID (`{"id": ...}`)."""
        body = _body(
            {
                "vacancyId": vacancy_id,
                "firstName": first_name,
                "lastName": last_name,
                "type": type,
                "email": email,
                "phone": phone,
                "prefix": prefix,
                "statusId": status_id,
                "employeeId": employee_id,
                "comment": comment,
                "web": web,
                "linkedInURL": linked_in_url,
                "desiredSalary": desired_salary,
                "startWorkDate": start_work_date,
                "location": location,
                "address": address,
                "appliedAt": applied_at,
                "gender": gender,
                "referralSource": referral_source,
                "referralName": referral_name,
                "acceptPool": accept_pool,
                "checkPolicyPrivacy": check_policy_privacy,
            }
        )
        return self._http.post_data(
            f"/private/recruitment/v1/candidates/companies/{self._config.company_id}/candidate-internal",
            body,
            drop_none=False,
        )

    def update_candidate(
        self,
        candidate_id: str,
        *,
        first_name: str = UNSET,
        last_name: str = UNSET,
        email: str = UNSET,
        phone: str = UNSET,
        prefix: str = UNSET,
        vacancy_id: str | None = UNSET,
        status_id: str | None = UNSET,
        type: str = UNSET,
        comment: str = UNSET,
        web: str = UNSET,
        linked_in_url: str = UNSET,
        desired_salary: str = UNSET,
        start_work_date: str = UNSET,
        evaluation: float = UNSET,
        location: str = UNSET,
        address: str = UNSET,
        applied_at: str = UNSET,
        gender: str = UNSET,
        referral_source: str = UNSET,
        referral_name: str = UNSET,
        accept_pool: bool = UNSET,
        check_policy_privacy: bool = UNSET,
        notify: bool = UNSET,
    ) -> CandidateDetail:
        """Update candidate fields. The API PUT is a full-object replace that requires
        companyId + firstName + lastName + email + phone + type, so this fetches the
        current candidate, applies the given changes on top, and injects companyId."""
        current = self._http.get_data(f"/private/recruitment/v1/candidates/{candidate_id}")
        if not isinstance(current, dict):
            current = {}
        # A field missing from the current candidate is left out (JS `undefined`);
        # one that is null is sent as null.
        carried = {key: current.get(key, UNSET) for key in _CANDIDATE_CARRY_OVER}
        changes = {
            "firstName": first_name,
            "lastName": last_name,
            "email": email,
            "phone": phone,
            "prefix": prefix,
            "vacancyId": vacancy_id,
            "statusId": status_id,
            "type": type,
            "comment": comment,
            "web": web,
            "linkedInURL": linked_in_url,
            "desiredSalary": desired_salary,
            "startWorkDate": start_work_date,
            "evaluation": evaluation,
            "location": location,
            "address": address,
            "appliedAt": applied_at,
            "gender": gender,
            "referralSource": referral_source,
            "referralName": referral_name,
            "acceptPool": accept_pool,
            "checkPolicyPrivacy": check_policy_privacy,
            "notify": notify,
        }
        body = _body({"companyId": self._config.company_id, **carried, **omit_unset(changes)})
        data = self._http.put_data(f"/api/v3/candidates/{candidate_id}", body, drop_none=False)
        return CandidateDetail.model_validate(data)

    def vacancy_verifications(
        self, *, search: str | None = None, limit: int | None = None, page: int | None = None
    ) -> Paginated[VacancyVerification]:
        """List vacancies blocked by the AI spam agent (statuses: ON_HOLD, ERROR, NOT_SPAM)."""
        params: dict[str, Any] = {
            "limit": limit if limit is not None else 20,
            "page": page if page is not None else 1,
        }
        if search:
            params["name[contains]"] = search
        response = self._http.get(
            f"/private/recruitment/v1/vacancy-verifications/companies/{self._config.company_id}", params
        )
        return Paginated[VacancyVerification].model_validate(response)

    def vacancy_categories(self) -> Paginated[VacancyCategory]:
        """List job categories available for a company's vacancies."""
        response = self._http.get(f"/api/v3/vacancies/{self._config.company_id}/category-vacancies")
        return Paginated[VacancyCategory].model_validate(response)

    def delete_vacancy(self, vacancy_id: str) -> None:
        """Permanently delete a vacancy."""
        self._http.delete(f"/api/v3/vacancies/{vacancy_id}")

    def delete_candidate(self, candidate_id: str) -> None:
        """Permanently delete a candidate."""
        self._http.delete(f"/api/v3/candidates/{candidate_id}")

    def unassign_candidate_from_vacancy(self, candidate_id: str) -> None:
        """Remove a candidate from a vacancy (sets vacancyId and statusId to null, candidate is kept)."""
        self.update_candidate(candidate_id, vacancy_id=None, status_id=None)

    def verify_subscription(self, subscription_id: str) -> None:
        """Mark a subscription as verified (not spam) in the spam-alerts panel."""
        self._http.put(f"/private/recruitment/v1/entity-reference-verifications/subscriptions/{subscription_id}/verify")

    def verify_vacancy_verification(self, vacancy_verification_id: str) -> None:
        """Mark a vacancy verification as verified (not spam) in the spam-alerts panel."""
        self._http.put(f"/private/recruitment/v1/vacancy-verifications/{vacancy_verification_id}/verify")

    def delete_vacancy_comment(self, vacancy_id: str, comment_id: str) -> None:
        """Delete an internal comment from a vacancy."""
        self._http.delete(f"/private/recruitment/v1/vacancies/{vacancy_id}/comments/{comment_id}")

    def delete_candidate_review(self, review_id: str) -> None:
        """Delete a recruiter review from a candidate."""
        self._http.delete(f"/private/recruitment/v1/candidates-review/{review_id}")

    def vacancy_portals(self, vacancy_id: str) -> List[VacancyPortalStatus]:
        """List the portals where a vacancy is currently published."""
        data = self._http.get_data(f"/private/recruitment/v1/vacancies/{vacancy_id}/portals")
        return [VacancyPortalStatus.model_validate(item) for item in data]
