from __future__ import annotations

import builtins
from typing import Any

from .._base import SesameModel
from ..config import ResolvedConfig
from ..http import HttpClient


class Department(SesameModel):
    """A company department as returned by the public Core API (`DepartmentForApiView`)."""

    id: str | None = None
    name: str | None = None


class DepartmentsModule:
    """Departments — plain REST listing of the session company's departments via the
    public Core API (`GET /public/core/v3/departments`).

    Unlike `EmployeesModule.by_department` / `ChecksModule.hours_by_department`,
    which aggregate through the BI Engine (and return `[]` for roles without BI
    access), this hits the REST endpoint scoped to the session's company, so it
    stays populated regardless of BI permissions.
    """

    def __init__(self, http: HttpClient, config: ResolvedConfig) -> None:
        self._http = http
        self._config = config

    def list(self, *, params: dict[str, Any] | None = None) -> builtins.list[Department]:
        """GET `/public/core/v3/departments` — list the session company's departments.
        `params` (the backend `DepartmentQueryParams`: pagination / order / search)
        goes to the query string as is.

        Deprecated: calls a Public API path with the user token, outside the SDK's
        contract. Use `sdk.core.department.list_by_company(company_id)` instead.
        """
        data = self._http.get_data("/public/core/v3/departments", params)
        return [Department.model_validate(item) for item in data]
