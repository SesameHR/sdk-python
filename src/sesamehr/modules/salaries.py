from __future__ import annotations

from typing import Any

from ..config import ResolvedConfig
from ..http import HttpClient


class SalariesModule:
    """Salaries & payroll roster — REST reads over the ApiContext v3 surface
    (`/api/v3`): the per-company payroll roster, an employee's salary history and
    current salary, and the per-employee gender report used for pay-gap
    dashboards. Company / employee ids default to the session's when omitted.

    Responses are the raw backend views, returned as decoded JSON.
    """

    def __init__(self, http: HttpClient, config: ResolvedConfig) -> None:
        self._http = http
        self._config = config

    def roster(
        self,
        from_: str,
        to: str,
        *,
        period: str,
        currency: str,
        company_id: str | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        """GET `/api/v3/companies/{company_id}/contracts-for-payroll` — the payroll
        roster (base salary, complements, job charge, department, office, ...).
        `from_`, `to` (`YYYY-MM-DD`), `period` (e.g. `monthly`) and `currency`
        (e.g. `EUR`) are required; `params` adds extra query keys (employee
        filter, pagination)."""
        company = company_id if company_id is not None else self._config.company_id
        query = {**(params or {}), "from": from_, "to": to, "period": period, "currency": currency}
        return self._http.get_data(f"/api/v3/companies/{company}/contracts-for-payroll", query)

    def history(
        self,
        employee_id: str | None = None,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        current: bool | None = None,
        show_all_salaries: bool | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        """GET `/api/v3/employees/{employee_id}/salaries` — an employee's salary history."""
        employee = employee_id if employee_id is not None else self._config.employee_id
        known = {
            "startDate": start_date,
            "endDate": end_date,
            "current": current,
            "showAllSalaries": show_all_salaries,
        }
        query = {**(params or {}), **{key: value for key, value in known.items() if value is not None}}
        return self._http.get_data(f"/api/v3/employees/{employee}/salaries", query)

    def current(self, employee_id: str | None = None) -> Any:
        """GET `/api/v3/employees/{employee_id}/current-salary` — an employee's current salary."""
        employee = employee_id if employee_id is not None else self._config.employee_id
        return self._http.get_data(f"/api/v3/employees/{employee}/current-salary")

    def gender_report(self, company_id: str | None = None, *, params: dict[str, Any] | None = None) -> Any:
        """GET `/api/v3/reports/{company_id}/gender-employees` — per-employee gender (for the M/F pay gap)."""
        company = company_id if company_id is not None else self._config.company_id
        return self._http.get_data(f"/api/v3/reports/{company}/gender-employees", params)

    def gender_report_statistics(self, company_id: str | None = None, *, params: dict[str, Any] | None = None) -> Any:
        """GET `/api/v3/reports/{company_id}/gender-employees-statistics` — aggregated gender statistics."""
        company = company_id if company_id is not None else self._config.company_id
        return self._http.get_data(f"/api/v3/reports/{company}/gender-employees-statistics", params)
