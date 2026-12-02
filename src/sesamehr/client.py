from typing import TypeVar

import httpx

from .auth import LoginResult, direct_login
from .autologin import AutoLoginResult, verify_auto_login_token
from .bi import BiClient
from .config import ResolvedConfig, SesameConfig, SesameEnvironment, resolve_config
from .http import HttpClient
from .modules.analytics import AnalyticsModule
from .modules.announcements import AnnouncementsModule
from .modules.checks import ChecksModule
from .modules.community import CommunityModule
from .modules.contracts import ContractsModule
from .modules.departments import DepartmentsModule
from .modules.documents import DocumentsModule
from .modules.employees import EmployeesModule
from .modules.evaluations import EvaluationsModule
from .modules.expenses import ExpensesModule
from .modules.job_charges import JobChargesModule
from .modules.notifications import NotificationsModule
from .modules.recruitment import RecruitmentModule
from .modules.reports import ReportsModule
from .modules.salaries import SalariesModule
from .modules.schedule_templates import ScheduleTemplatesModule
from .modules.team import TeamModule
from .modules.vacations import VacationsModule
from .modules.work_stats import WorkStatsModule
from .private._accessors import PrivateContextsMixin

# Upper bound on the memoized `as_()` instances, so a long-running process
# that acts as many employees cannot leak (same cap as TS).
_MAX_ACTORS = 256

_SDK = TypeVar("_SDK", bound="SesameSDK")


class SesameSDK(PrivateContextsMixin):
    """Synchronous client for the Sesame HR API.

    Authenticates with a private token — no OAuth required:

        sdk = SesameSDK(token="...", region="EU1", company_id="...", employee_id="...")
        sdk.employees.working()

    Or with email + password (same flow the SSO uses internally):

        sdk = SesameSDK.login("user@company.com", "****")
    """

    def __init__(
        self,
        config: SesameConfig | None = None,
        *,
        token: str | None = None,
        region: str | None = None,
        company_id: str | None = None,
        employee_id: str | None = None,
        environment: SesameEnvironment | None = None,
        base_url: str | None = None,
        bi_base_url: str | None = None,
        timeout: float | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if config is None:
            # model_validate: the required fields may be None here, and pydantic
            # rejects them exactly as the keyword constructor would.
            config = SesameConfig.model_validate(
                {
                    "token": token,
                    "region": region,
                    "company_id": company_id,
                    "employee_id": employee_id,
                    "environment": environment,
                    "base_url": base_url,
                    "bi_base_url": bi_base_url,
                    "timeout": timeout,
                }
            )
        resolved = resolve_config(config)
        client = httpx.Client(timeout=resolved.timeout, transport=transport)
        self._setup(config, resolved, client, owns_client=True)

    def _setup(self, seed: SesameConfig, resolved: ResolvedConfig, client: httpx.Client, *, owns_client: bool) -> None:
        super().__init__()
        # The config this instance was built from: the seed for `as_()`.
        self._seed_config = seed
        # Memoized actor-scoped instances, keyed by (employee_id, company_id).
        self._actors: dict[tuple[str, str], SesameSDK] = {}
        self._owns_client = owns_client
        self.config: ResolvedConfig = resolved
        self._client = client

        http = HttpClient(self.config, self._client)
        bi = BiClient(self.config, self._client)
        self._http = http
        self._bi = bi

        self.employees = EmployeesModule(bi, http, self.config)
        self.checks = ChecksModule(bi, http, self.config)
        self.vacations = VacationsModule(bi, http, self.config)
        self.work_stats = WorkStatsModule(http, self.config)
        self.evaluations = EvaluationsModule(http, self.config)
        self.documents = DocumentsModule(http, self.config)
        self.expenses = ExpensesModule(http, self.config)
        self.announcements = AnnouncementsModule(http, self.config)
        self.job_charges = JobChargesModule(http, self.config)
        self.recruitment = RecruitmentModule(http, self.config)
        self.team = TeamModule(bi, http, self.config)
        self.reports = ReportsModule(bi, self.config)
        self.contracts = ContractsModule(bi, self.config)
        self.notifications = NotificationsModule(http, self.config)
        self.community = CommunityModule(http, self.config)
        self.departments = DepartmentsModule(http, self.config)
        self.analytics = AnalyticsModule(bi, self.config.employee_id)
        self.salaries = SalariesModule(http, self.config)
        self.schedule_templates = ScheduleTemplatesModule(http, self.config)

    def as_(self: _SDK, employee_id: str, *, company_id: str | None = None) -> _SDK:
        """Return an SDK bound to a different **actor**: a different `ESID`
        (employee) and optionally a different `CSID` (company) tenant header.
        TS `sdk.as(employeeId, { companyId })` (`as` is a Python keyword).

        Every module of the returned instance, BI included, is rebuilt against
        the derived config, so actor-less methods (`checks.clock_in()`,
        `checks.clock_out()`, private `request.*`, …) act as that employee.

        The original instance is untouched; results are memoized per actor (up
        to 256, oldest evicted first), so calling it in a loop is cheap.
        `sdk.as_(<current employee_id>)` returns `sdk` itself, and
        `sdk.as_(a).as_(b)` resolves to `b`. Derived instances share this
        instance's HTTP connection pool: closing them is a no-op, closing this
        one closes theirs.

        **This is NOT admin impersonation.** The backend only accepts an ESID
        among the active employee records of the token's own user (anything
        else fails with 401), and only honours a CSID for a super-admin or a
        company in the same group where the employee holds a permission. Use it
        for multi-company / multi-employee users, not to act as a colleague.

            acting = sdk.as_("11111111-2222-3333-4444-555555555555")
            acting.checks.clock_in()
        """
        seed = self._seed_config
        company = company_id if company_id is not None else seed.company_id

        if employee_id == seed.employee_id and company == seed.company_id:
            return self

        key = (employee_id, company)
        cached = self._actors.get(key)
        if cached is not None:
            return cached  # type: ignore[return-value]

        derived_seed = seed.model_copy(update={"employee_id": employee_id, "company_id": company})
        derived = type(self).__new__(type(self))
        derived._setup(derived_seed, resolve_config(derived_seed), self._client, owns_client=False)

        # Bounded FIFO: dicts keep insertion order, so the first key is the oldest.
        if len(self._actors) >= _MAX_ACTORS:
            del self._actors[next(iter(self._actors))]
        self._actors[key] = derived

        return derived

    @classmethod
    def login(
        cls,
        email: str,
        password: str,
        *,
        server: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> "SesameSDK":
        """Login with email + password directly against the Sesame API.
        No OAuth, no redirects, no client registration needed.

            sdk = SesameSDK.login("user@company.com", "****")
            employees = sdk.employees.working()

        `server="sq1"` … `"sq13"` logs into an internal dev server instead
        (development only, see `direct_login`).
        """
        result = direct_login(email, password, server=server, transport=transport)
        return cls(result.sdk_config, transport=transport)

    @classmethod
    def login_with_details(
        cls,
        email: str,
        password: str,
        *,
        server: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> tuple["SesameSDK", LoginResult]:
        """Login and return both the SDK instance and the login details."""
        details = direct_login(email, password, server=server, transport=transport)
        return cls(details.sdk_config, transport=transport), details

    @classmethod
    def auto_login(cls, token: str, region: str, *, transport: httpx.BaseTransport | None = None) -> "SesameSDK":
        """Auto-login using a single-use token from a Sesame HR redirect.

            # URL: https://myapp.com/?token=abc123&sesameRegion=back-eu1
            sdk = SesameSDK.auto_login("abc123", "back-eu1")
        """
        result = verify_auto_login_token(token, region, transport=transport)
        return cls(result.sdk_config, transport=transport)

    @classmethod
    def auto_login_with_details(
        cls, token: str, region: str, *, transport: httpx.BaseTransport | None = None
    ) -> tuple["SesameSDK", AutoLoginResult]:
        """Auto-login and return both the SDK instance and the profile details."""
        details = verify_auto_login_token(token, region, transport=transport)
        return cls(details.sdk_config, transport=transport), details

    def close(self) -> None:
        """Close the HTTP connection pool. A no-op on `as_()` instances, which
        share the pool of the instance they were derived from."""
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "SesameSDK":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
