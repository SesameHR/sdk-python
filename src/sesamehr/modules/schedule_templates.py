from __future__ import annotations

import builtins
from typing import Any

from .._base import SesameModel
from ..config import ResolvedConfig
from ..http import HttpClient


class ScheduleTemplate(SesameModel):
    """A schedule template from the company catalog (ApiContext v3)."""

    id: str | None = None
    name: str | None = None
    # Template kind: Fixed / Flexible / Remote (Fijo / Flexible / Remoto).
    type: str | None = None


class ScheduleTemplatesModule:
    """Schedule templates — REST catalog reads over the ApiContext v3 surface
    (`/api/v3`): the company's schedule-template catalog and the templates of an
    employee. Company / employee ids default to the session's when omitted.

    Distinct from `sdk.schedule.schedule_template`, which wraps the private
    `/private/schedule/v1/entity-schedule-templates` (assigned templates).
    """

    def __init__(self, http: HttpClient, config: ResolvedConfig) -> None:
        self._http = http
        self._config = config

    def list(
        self, company_id: str | None = None, *, params: dict[str, Any] | None = None
    ) -> builtins.list[ScheduleTemplate]:
        """GET `/api/v3/companies/{company_id}/schedule-templates` — the company's catalog."""
        company = company_id if company_id is not None else self._config.company_id
        data = self._http.get_data(f"/api/v3/companies/{company}/schedule-templates", params)
        return [ScheduleTemplate.model_validate(item) for item in data]

    def for_employee(
        self, employee_id: str | None = None, *, params: dict[str, Any] | None = None
    ) -> builtins.list[ScheduleTemplate]:
        """GET `/api/v3/employees/{employee_id}/schedule-templates` — an employee's templates."""
        employee = employee_id if employee_id is not None else self._config.employee_id
        data = self._http.get_data(f"/api/v3/employees/{employee}/schedule-templates", params)
        return [ScheduleTemplate.model_validate(item) for item in data]
