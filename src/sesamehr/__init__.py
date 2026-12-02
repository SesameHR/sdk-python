from importlib import import_module
from typing import TYPE_CHECKING, Any

from .auth import EmployeeEntry, LoginResult, direct_login
from .autologin import AutoLoginProfile, AutoLoginResult, verify_auto_login_token
from .bi import BiClient, BiOrderBy, BiQuery, BiSelectField, BiWhereCondition
from .client import SesameSDK
from .config import ResolvedConfig, SesameConfig, SesameEnvironment, resolve_config
from .errors import SesameApiError, SesameConnectionError, SesameError, SesameValidationError
from .http import HttpClient
from .modules.analytics import AnalyticsModule
from .modules.announcements import Announcement, AnnouncementsModule
from .modules.checks import (
    CheckAggregation,
    CheckEntry,
    CheckRequestEntry,
    CheckResult,
    ChecksModule,
    Coordinates,
    WorkBreak,
)
from .modules.community import (
    Channel,
    Comment,
    CommunityAuthor,
    CommunityMeta,
    CommunityModule,
    CommunityPage,
    Post,
    PostChannelRef,
    Reaction,
)
from .modules.contracts import Contract, ContractGroupCount, ContractsModule
from .modules.departments import DepartmentsModule
from .modules.documents import Directory, DocumentsModule, SesameDocument
from .modules.employees import (
    Employee,
    EmployeeGroupCount,
    EmployeesModule,
    EntityPermission,
    EntityRole,
    MeProfile,
    PermissionVisibilities,
)
from .modules.evaluations import Evaluation, EvaluationResults, EvaluationsModule
from .modules.expenses import Expense, ExpenseCategory, ExpensePage, ExpensesModule
from .modules.job_charges import JobCharge, JobChargeEmployee, JobChargesModule
from .modules.notifications import NotificationsModule
from .modules.recruitment import Candidate, RecruitmentModule, Vacancy, VacancyTotals
from .modules.reports import BI_TABLES, BI_TEMPORAL, ReportsModule
from .modules.salaries import SalariesModule
from .modules.schedule_templates import ScheduleTemplatesModule
from .modules.team import TeamCheck, TeamGroupCount, TeamMember, TeamModule, TeamRequestEntry
from .modules.vacations import DayOff, DayOffGroupCount, DayOffRequest, VacationCalendar, VacationsModule
from .modules.work_stats import WorkStatsModule, WorkStatsResult
from .modules.evaluations import (
    Assignee,
    Block,
    EmployeeEvaluationForm,
    Form,
    FormType,
    ORG_CHART_COLORS,
    Question,
    QuestionOption,
)
from .modules.announcements import (
    AnnouncementsAdminModule,
)
from .modules.notifications import (
    NotificationEntry,
)
from .modules.work_stats import (
    WorkedHoursEntry,
)
from .modules.departments import (
    Department,
)
from .modules.schedule_templates import (
    ScheduleTemplate,
)
from .modules.analytics import (
    AgeBucket,
    ChecksByDeviceRow,
    ChecksByOfficeRow,
    ChecksByWorkCheckTypeRow,
    CompanyInfo,
    DailyShiftDay,
    DayOffKind,
    DayOffRequestRow,
    DayOffRequestStatus,
    DayOffRequestType,
    DayOffTimeType,
    EmployeeProfileCompleteness,
    EmployeeProfileField,
    EmployeesByGroupRow,
    EmployeesByRoleRow,
    MIN_GROUP_SIZE,
    PROFILE_BLANK_LABEL,
    PROFILE_OTHERS_LABEL,
    ProfileDistributionEntry,
    ProfileDistributionField,
    ScheduleTemplateRow,
    VacationDayOff,
    WorkforceDemographics,
)
from .modules.recruitment import (
    CandidateDetail,
    CandidateHistoryEntry,
    CandidatePipeline,
    CandidatePipelineStatus,
    CandidateReview,
    CandidateReviewsResult,
    CandidateSourceType,
    CandidateStatus,
    CommentAuthor,
    EmployeeSmall,
    VacancyAvatar,
    VacancyCategory,
    VacancyComment,
    VacancyEmployeeView,
    VacancyFormFields,
    VacancyLastComment,
    VacancyManager,
    VacancyPortal,
    VacancyPortalStatus,
    VacancyTaxonomy,
    VacancyVerification,
)
from .modules.checks import (
    CheckPunch,
    CheckPunchCoordinates,
    CheckType,
)
from .private import PrivateApiModule
from .retry import with_retry
from .types import Paginated, PaginationMeta, employee_filter

# Private API context classes are exported like TS `src/index.ts` does, but
# imported on first use (PEP 562) so that `import sesamehr` stays light.
_LAZY_EXPORTS: dict[str, str] = {
    "FrontMetaDataModule": ".private.front_metadata",
    "FrontMetaData": ".private.front_metadata",
    "CoreModule": ".private.core",
    "ScheduleModule": ".private.schedule",
    "ContractContextModule": ".private.contract",
    "DocumentContextModule": ".private.document",
    "RequestContextModule": ".private.request",
    "OnboardingContextModule": ".private.onboarding",
    "PollContextModule": ".private.poll",
    "RecruitmentContextModule": ".private.recruitment",
    "BoostContextModule": ".private.boost",
    "CommunityContextModule": ".private.community",
    "BlogContextModule": ".private.blog",
    "ComplaintBoxContextModule": ".private.complaint_box",
    "OkrContextModule": ".private.okr",
    "TrainingContextModule": ".private.training",
    "ReactionContextModule": ".private.reaction",
    "OneToOneContextModule": ".private.one_to_one",
    "ExpenseContextModule": ".private.expense",
    "PayrollContextModule": ".private.payroll",
    "CardContextModule": ".private.card",
    "FlexibleRetributionContextModule": ".private.flexible_retribution",
    "SalaryInAdvanceContextModule": ".private.salary_in_advance",
    "BillingContextModule": ".private.billing",
    "NotificationContextModule": ".private.notification",
    "ThirdPartyContextModule": ".private.third_party",
    "StatisticsContextModule": ".private.statistics",
    "BookingContextModule": ".private.booking",
    "ProjectContextModule": ".private.project",
    "CustomEmailContextModule": ".private.custom_email",
    "HistoryContextModule": ".private.history",
    "AdviserContextModule": ".private.adviser",
    "ExternalAppContextModule": ".private.external_app",
    "ApprovalFlowContextModule": ".private.approval_flow",
    "WhatsappContextModule": ".private.whatsapp",
    "AgendaContextModule": ".private.agenda",
    "DiscussionContextModule": ".private.discussion",
    "CheckBackupContextModule": ".private.check_backup",
    "ModularReportContextModule": ".private.modular_report",
    "MarketPlaceContextModule": ".private.market_place",
    "FoodContextModule": ".private.food",
    "AiContextModule": ".private.ai",
}

if TYPE_CHECKING:
    from .private.front_metadata import FrontMetaDataModule
    from .private.front_metadata import FrontMetaData
    from .private.core import CoreModule
    from .private.schedule import ScheduleModule
    from .private.contract import ContractContextModule
    from .private.document import DocumentContextModule
    from .private.request import RequestContextModule
    from .private.onboarding import OnboardingContextModule
    from .private.poll import PollContextModule
    from .private.recruitment import RecruitmentContextModule
    from .private.boost import BoostContextModule
    from .private.community import CommunityContextModule
    from .private.blog import BlogContextModule
    from .private.complaint_box import ComplaintBoxContextModule
    from .private.okr import OkrContextModule
    from .private.training import TrainingContextModule
    from .private.reaction import ReactionContextModule
    from .private.one_to_one import OneToOneContextModule
    from .private.expense import ExpenseContextModule
    from .private.payroll import PayrollContextModule
    from .private.card import CardContextModule
    from .private.flexible_retribution import FlexibleRetributionContextModule
    from .private.salary_in_advance import SalaryInAdvanceContextModule
    from .private.billing import BillingContextModule
    from .private.notification import NotificationContextModule
    from .private.third_party import ThirdPartyContextModule
    from .private.statistics import StatisticsContextModule
    from .private.booking import BookingContextModule
    from .private.project import ProjectContextModule
    from .private.custom_email import CustomEmailContextModule
    from .private.history import HistoryContextModule
    from .private.adviser import AdviserContextModule
    from .private.external_app import ExternalAppContextModule
    from .private.approval_flow import ApprovalFlowContextModule
    from .private.whatsapp import WhatsappContextModule
    from .private.agenda import AgendaContextModule
    from .private.discussion import DiscussionContextModule
    from .private.check_backup import CheckBackupContextModule
    from .private.modular_report import ModularReportContextModule
    from .private.market_place import MarketPlaceContextModule
    from .private.food import FoodContextModule
    from .private.ai import AiContextModule


def __getattr__(name: str) -> Any:
    module = _LAZY_EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(module, __name__), name)
    globals()[name] = value
    return value


__version__ = "0.8.0b10"

__all__ = [
    # Client
    "SesameSDK",
    # Auth
    "direct_login",
    "EmployeeEntry",
    "LoginResult",
    # Autologin
    "verify_auto_login_token",
    "AutoLoginProfile",
    "AutoLoginResult",
    # Config
    "SesameConfig",
    "ResolvedConfig",
    "SesameEnvironment",
    "resolve_config",
    # Shared types
    "Paginated",
    "PaginationMeta",
    "employee_filter",
    # Errors
    "SesameError",
    "SesameApiError",
    "SesameConnectionError",
    "SesameValidationError",
    # Clients
    "HttpClient",
    "BiClient",
    "BiQuery",
    "BiSelectField",
    "BiWhereCondition",
    "BiOrderBy",
    # Retry
    "with_retry",
    # Modules
    "EmployeesModule",
    "ChecksModule",
    "DepartmentsModule",
    "SalariesModule",
    "ScheduleTemplatesModule",
    "VacationsModule",
    "WorkStatsModule",
    "EvaluationsModule",
    "DocumentsModule",
    "ExpensesModule",
    "AnnouncementsModule",
    "JobChargesModule",
    "RecruitmentModule",
    "TeamModule",
    "ReportsModule",
    "BI_TABLES",
    "BI_TEMPORAL",
    "ContractsModule",
    "AnalyticsModule",
    "NotificationsModule",
    "CommunityModule",
    # Private API foundation
    "PrivateApiModule",
    # Module models
    "Employee",
    "EmployeeGroupCount",
    "MeProfile",
    "EntityPermission",
    "EntityRole",
    "PermissionVisibilities",
    "CheckEntry",
    "CheckAggregation",
    "CheckResult",
    "CheckRequestEntry",
    "Coordinates",
    "WorkBreak",
    "VacationCalendar",
    "DayOff",
    "DayOffRequest",
    "DayOffGroupCount",
    "WorkStatsResult",
    "Evaluation",
    "EvaluationResults",
    "Directory",
    "SesameDocument",
    "Expense",
    "ExpenseCategory",
    "ExpensePage",
    "Announcement",
    "JobCharge",
    "JobChargeEmployee",
    "Vacancy",
    "VacancyTotals",
    "Candidate",
    "TeamMember",
    "TeamCheck",
    "TeamRequestEntry",
    "TeamGroupCount",
    "Contract",
    "ContractGroupCount",
    "Channel",
    "Post",
    "PostChannelRef",
    "Comment",
    "CommunityAuthor",
    "CommunityPage",
    "CommunityMeta",
    "Reaction",
    "Form",
    "FormType",
    "Block",
    "Question",
    "QuestionOption",
    "Assignee",
    "EmployeeEvaluationForm",
    "ORG_CHART_COLORS",
    "AnnouncementsAdminModule",
    "NotificationEntry",
    "WorkedHoursEntry",
    "Department",
    "ScheduleTemplate",
    "MIN_GROUP_SIZE",
    "PROFILE_OTHERS_LABEL",
    "PROFILE_BLANK_LABEL",
    "VacationDayOff",
    "DayOffRequestRow",
    "DailyShiftDay",
    "EmployeeProfileCompleteness",
    "ProfileDistributionEntry",
    "AgeBucket",
    "WorkforceDemographics",
    "EmployeesByRoleRow",
    "EmployeesByGroupRow",
    "CompanyInfo",
    "ChecksByDeviceRow",
    "ChecksByOfficeRow",
    "ChecksByWorkCheckTypeRow",
    "ScheduleTemplateRow",
    "DayOffRequestType",
    "DayOffRequestStatus",
    "DayOffTimeType",
    "DayOffKind",
    "EmployeeProfileField",
    "ProfileDistributionField",
    "VacancyTaxonomy",
    "VacancyFormFields",
    "VacancyEmployeeView",
    "VacancyLastComment",
    "EmployeeSmall",
    "CandidateStatus",
    "CandidateDetail",
    "CandidateSourceType",
    "CandidateHistoryEntry",
    "CandidateReview",
    "CandidateReviewsResult",
    "CommentAuthor",
    "VacancyComment",
    "VacancyManager",
    "VacancyAvatar",
    "VacancyPortal",
    "VacancyPortalStatus",
    "CandidatePipelineStatus",
    "CandidatePipeline",
    "VacancyCategory",
    "VacancyVerification",
    "CheckType",
    "CheckPunch",
    "CheckPunchCoordinates",
    # Private API contexts (lazy)
    "FrontMetaDataModule",
    "FrontMetaData",
    "CoreModule",
    "ScheduleModule",
    "ContractContextModule",
    "DocumentContextModule",
    "RequestContextModule",
    "OnboardingContextModule",
    "PollContextModule",
    "RecruitmentContextModule",
    "BoostContextModule",
    "CommunityContextModule",
    "BlogContextModule",
    "ComplaintBoxContextModule",
    "OkrContextModule",
    "TrainingContextModule",
    "ReactionContextModule",
    "OneToOneContextModule",
    "ExpenseContextModule",
    "PayrollContextModule",
    "CardContextModule",
    "FlexibleRetributionContextModule",
    "SalaryInAdvanceContextModule",
    "BillingContextModule",
    "NotificationContextModule",
    "ThirdPartyContextModule",
    "StatisticsContextModule",
    "BookingContextModule",
    "ProjectContextModule",
    "CustomEmailContextModule",
    "HistoryContextModule",
    "AdviserContextModule",
    "ExternalAppContextModule",
    "ApprovalFlowContextModule",
    "WhatsappContextModule",
    "AgendaContextModule",
    "DiscussionContextModule",
    "CheckBackupContextModule",
    "ModularReportContextModule",
    "MarketPlaceContextModule",
    "FoodContextModule",
    "AiContextModule",
]
