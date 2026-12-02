from __future__ import annotations

from pydantic import Field

from .._base import SesameModel
from ..config import ResolvedConfig
from ..http import HttpClient


class ChecksOrigin(SesameModel):
    mobile: int = 0
    web: int = 0


class ChecksOutsideOffice(SesameModel):
    inside: int = 0
    outside: int = 0


class ChecksGeo(SesameModel):
    with_: int = Field(0, alias="with")
    without: int = 0


class WorkStatsResult(SesameModel):
    seconds_worked: int = 0
    seconds_to_work: int = 0
    balance: int = 0
    worked_days: int = 0
    days_to_work: int = 0
    avg_in_seconds: int = 0
    avg_out_seconds: int = 0
    avg_work_break_seconds: int = 0
    checks_count: int = 0
    work_breaks_count: int = 0
    vacations_count: int = 0
    permissions_count: int = 0
    avg_schedule_seconds: int = 0
    checks_origin: ChecksOrigin = Field(default_factory=ChecksOrigin)
    checks_outside_office: ChecksOutsideOffice = Field(default_factory=ChecksOutsideOffice)
    checks_geo: ChecksGeo = Field(default_factory=ChecksGeo)


class WorkedHoursEntry(SesameModel):
    """A per-employee worked-vs-expected row from the public worked-hours report
    (`SumComputedHourStatForApiView`)."""

    employee_id: str | None = None
    seconds_worked: int | None = None
    seconds_to_work: int | None = None
    seconds_balance: int | None = None


class WorkStatsModule:
    """Work statistics — hours worked vs expected, balance, averages, and check origin breakdowns."""

    def __init__(self, http: HttpClient, config: ResolvedConfig) -> None:
        self._http = http
        self._config = config

    def summary(self, from_: str, to: str, *, employee_id: str | None = None) -> WorkStatsResult:
        """Employee statistics via REST (same endpoint as MCP)."""
        response = self._http.post(
            "/api/v3/employees-statistics",
            {
                "employeeIds": [employee_id if employee_id is not None else self._config.employee_id],
                "from": from_,
                "to": to,
            },
        )
        return WorkStatsResult.model_validate(response["data"])

    def worked_hours(
        self,
        from_: str,
        to: str,
        *,
        employee_ids: list[str] | None = None,
        with_checks: bool | None = None,
        page: int | None = None,
        items_per_page: int | None = None,
    ) -> list[WorkedHoursEntry]:
        """GET `/public/schedule/v1/reports/worked-hours` — worked vs expected hours
        per employee for a date range, optionally restricted to `employee_ids`
        (omit for the whole company). Unlike `summary` (single employee), this
        report takes a multi-employee filter, so you can aggregate by department.

        Deprecated: calls a Public API path with the user token, outside the SDK's
        contract. Use `sdk.schedule.computed_hour_stat.list(...)` (private); it
        returns one row per employee per day and filters by a single employee.
        """
        data = self._http.get_data(
            "/public/schedule/v1/reports/worked-hours",
            {
                "from": from_,
                "to": to,
                "employeeIds": employee_ids,
                "withChecks": with_checks,
                "page": page,
                "itemsPerPage": items_per_page,
            },
        )
        return [WorkedHoursEntry.model_validate(item) for item in data]
