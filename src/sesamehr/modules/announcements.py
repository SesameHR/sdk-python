from __future__ import annotations

import builtins
from pathlib import PurePath
from typing import IO, Any, Union

from .._base import SesameModel
from ..config import ResolvedConfig
from ..http import HttpClient
from ..types import Paginated

FileContent = Union[bytes, IO[bytes]]

_BASE = "/private/notification/v1"
# The email-delivery config lives in the v3 CoreContext, NOT NotificationContext.
_CORE_BASE = "/api/v3"


class Announcement(SesameModel):
    id: str | None = None
    title: str | None = None
    type: str | None = None
    sent_at: str | None = None
    i_read_it: bool | None = None


def _page(limit: int | None, page: int | None, **extra: Any) -> dict[str, Any]:
    """`limit ?? 20`, `page ?? 1` plus optional keys (None is skipped in the query)."""
    return {"limit": limit if limit is not None else 20, "page": page if page is not None else 1, **extra}


class AnnouncementsAdminModule:
    """Admin / back-office operations for Announcements: authoring, analytics,
    audience management, targeting and configuration. Exposed as
    `announcements.admin`.

    Response shapes for analytics/audience/targeting rows are not confirmed
    against real data, so they are returned as plain dicts / decoded JSON.
    """

    def __init__(self, http: HttpClient, config: ResolvedConfig) -> None:
        self._http = http
        self._config = config

    # --- Authoring ---

    def create(
        self,
        *,
        sender_id: str,
        status: str,
        title: str | None = None,
        message: str | None = None,
        content: str | None = None,
        type: str | None = None,
        article_id: str | None = None,
        all_company: bool | None = None,
        employee_ids: builtins.list[str] | None = None,
        department_ids: builtins.list[str] | None = None,
        office_ids: builtins.list[str] | None = None,
        company_ids: builtins.list[str] | None = None,
    ) -> Announcement:
        """Create an announcement. `status` is "draft" or "published" (scheduling
        is intentionally not supported); the company comes from the session."""
        data = self._http.post_data(
            f"{_BASE}/announcements",
            {
                "senderId": sender_id,
                "status": status,
                "title": title,
                "message": message,
                "content": content,
                "type": type,
                "articleId": article_id,
                "allCompany": all_company,
                "employeeIds": employee_ids,
                "departmentIds": department_ids,
                "officeIds": office_ids,
                "companyIds": company_ids,
            },
        )
        return Announcement.model_validate(data)

    def update(
        self,
        announcement_id: str,
        *,
        status: str,
        title: str | None = None,
        message: str | None = None,
        content: str | None = None,
        image: str | None = None,
        type: str | None = None,
        article_id: str | None = None,
        all_company: bool | None = None,
        employee_ids: builtins.list[str] | None = None,
        department_ids: builtins.list[str] | None = None,
        office_ids: builtins.list[str] | None = None,
        company_ids: builtins.list[str] | None = None,
    ) -> Announcement:
        """Update an announcement. The backend picks its validator from `status`."""
        data = self._http.put_data(
            f"{_BASE}/announcements/{announcement_id}",
            {
                "status": status,
                "title": title,
                "message": message,
                "content": content,
                "image": image,
                "type": type,
                "articleId": article_id,
                "allCompany": all_company,
                "employeeIds": employee_ids,
                "departmentIds": department_ids,
                "officeIds": office_ids,
                "companyIds": company_ids,
            },
        )
        return Announcement.model_validate(data)

    def delete(self, announcement_id: str) -> None:
        """Delete an announcement."""
        self._http.delete(f"{_BASE}/announcements/{announcement_id}")

    def duplicate(self, announcement_ids: builtins.list[str]) -> None:
        """Duplicate one or more announcements."""
        self._http.post(f"{_BASE}/announcements/duplicate", {"announcementIds": announcement_ids})

    def archive(self, announcement_ids: builtins.list[str]) -> None:
        """Archive one or more announcements."""
        self._http.post(f"{_BASE}/announcements/archive", {"announcementIds": announcement_ids})

    def unarchive(self, announcement_ids: builtins.list[str]) -> None:
        """Unarchive one or more announcements."""
        self._http.post(f"{_BASE}/announcements/unarchive", {"announcementIds": announcement_ids})

    def bulk_delete(self, announcement_ids: builtins.list[str]) -> None:
        """Delete a batch of announcements."""
        self._http.delete(f"{_BASE}/announcements/bulk-delete", {"announcementIds": announcement_ids})

    def upload_image(self, announcement_id: str, file: FileContent, file_name: str | None = None) -> None:
        """Attach an image to an announcement (multipart, field `image`). Without
        `file_name` the part is named like `FormData.append` names it in TS: the
        file object's own name, or `blob` for raw bytes."""
        name = file_name or PurePath(str(getattr(file, "name", "blob"))).name
        self._http.upload(f"{_BASE}/announcements/{announcement_id}/image", files={"image": (name, file)})

    def delete_image(self, announcement_id: str) -> None:
        """Remove the image from an announcement."""
        self._http.delete(f"{_BASE}/announcements/{announcement_id}/image")

    # --- Listings ---

    def list(
        self,
        *,
        limit: int | None = None,
        page: int | None = None,
        search: str | None = None,
        order_by: str | None = None,
    ) -> Paginated[Announcement]:
        """List announcements (admin view), paginated. `search` matches title and
        sender name; `order_by` is an order clause such as "sentAt desc"."""
        response = self._http.get(f"{_BASE}/announcements", _page(limit, page, search=search, orderBy=order_by))
        return Paginated[Announcement].model_validate(response)

    def list_all_group(
        self, *, limit: int | None = None, page: int | None = None, search: str | None = None
    ) -> Paginated[Announcement]:
        """List announcements across the whole company group."""
        response = self._http.get(f"{_BASE}/announcements-all-group", _page(limit, page, search=search))
        return Paginated[Announcement].model_validate(response)

    def list_all_group_dashboard(
        self, *, limit: int | None = None, page: int | None = None, search: str | None = None
    ) -> Paginated[Announcement]:
        """List announcements across the group for the dashboard view."""
        response = self._http.get(f"{_BASE}/announcements-all-group-dashboard", _page(limit, page, search=search))
        return Paginated[Announcement].model_validate(response)

    # --- Analytics ---

    def viewers(
        self, announcement_id: str, *, limit: int | None = None, page: int | None = None
    ) -> Paginated[dict[str, Any]]:
        """List employees who viewed an announcement (paginated)."""
        return self._paginated_rows(f"{_BASE}/announcements/{announcement_id}/viewers", _page(limit, page))

    def receivers(
        self, announcement_id: str, *, limit: int | None = None, page: int | None = None, search: str | None = None
    ) -> Paginated[dict[str, Any]]:
        """List an announcement's receivers (paginated)."""
        return self._paginated_rows(
            f"{_BASE}/announcements/{announcement_id}/receivers", _page(limit, page, search=search)
        )

    def device_analytics(self, announcement_id: str) -> Any:
        """Device-breakdown analytics for an announcement."""
        return self._http.get_data(f"{_BASE}/announcements/{announcement_id}/device-analytics")

    def reach_analytics(self, announcement_id: str) -> Any:
        """Reach analytics for an announcement."""
        return self._http.get_data(f"{_BASE}/announcements/{announcement_id}/reach-analytics")

    def traffic_analytics(self, announcement_id: str) -> Any:
        """Traffic analytics for an announcement."""
        return self._http.get_data(f"{_BASE}/announcements/{announcement_id}/traffic-analytics")

    def read_status(
        self, announcement_id: str, *, limit: int | None = None, page: int | None = None, search: str | None = None
    ) -> Paginated[dict[str, Any]]:
        """Employees who read an announcement (paginated)."""
        return self._paginated_rows(
            f"{_BASE}/announcements/{announcement_id}/employee-read-status", _page(limit, page, search=search)
        )

    def unread_status(
        self, announcement_id: str, *, limit: int | None = None, page: int | None = None, search: str | None = None
    ) -> Paginated[dict[str, Any]]:
        """Employees who have NOT read an announcement (paginated)."""
        return self._paginated_rows(
            f"{_BASE}/announcements/{announcement_id}/employee-unread-status", _page(limit, page, search=search)
        )

    def react_status(
        self, announcement_id: str, *, limit: int | None = None, page: int | None = None, search: str | None = None
    ) -> Paginated[dict[str, Any]]:
        """Employees who reacted to an announcement (paginated)."""
        return self._paginated_rows(
            f"{_BASE}/announcements/{announcement_id}/employee-react-status", _page(limit, page, search=search)
        )

    def not_react_status(
        self, announcement_id: str, *, limit: int | None = None, page: int | None = None, search: str | None = None
    ) -> Paginated[dict[str, Any]]:
        """Employees who did NOT react to an announcement (paginated)."""
        return self._paginated_rows(
            f"{_BASE}/announcements/{announcement_id}/employee-not-react-status", _page(limit, page, search=search)
        )

    # --- Audience (company-scoped) ---

    def assigned(
        self,
        announcement_id: str,
        entity_type: str,
        *,
        limit: int | None = None,
        page: int | None = None,
        search: str | None = None,
    ) -> Paginated[dict[str, Any]]:
        """List the entities of a type ("employee" | "department" | "office" |
        "company", or "all" to span every kind) assigned to an announcement."""
        return self._paginated_rows(
            f"{self._audience_base(announcement_id)}/assigned-{entity_type}", _page(limit, page, search=search)
        )

    def not_assigned(
        self,
        announcement_id: str,
        entity_type: str,
        *,
        limit: int | None = None,
        page: int | None = None,
        search: str | None = None,
    ) -> Paginated[dict[str, Any]]:
        """List the entities of a type NOT assigned to an announcement (paginated)."""
        return self._paginated_rows(
            f"{self._audience_base(announcement_id)}/not-assigned-{entity_type}", _page(limit, page, search=search)
        )

    def assign(self, announcement_id: str, entity_type: str, entity_reference_id: str) -> None:
        """Assign a single entity (of the given type) to an announcement's audience."""
        self._http.post(
            f"{self._audience_base(announcement_id)}/{entity_type}", {"entityReferenceId": entity_reference_id}
        )

    def unassign(self, announcement_id: str, entity_type: str, entity_reference_id: str) -> None:
        """Unassign a single entity from an announcement's audience."""
        self._http.delete(
            f"{self._audience_base(announcement_id)}/{entity_type}", {"entityReferenceId": entity_reference_id}
        )

    def assign_all(
        self,
        announcement_id: str,
        entity_type: str,
        *,
        office_ids: builtins.list[str] | None = None,
        department_ids: builtins.list[str] | None = None,
        not_assigned: builtins.list[str] | None = None,
        entity_group_ids: builtins.list[str] | None = None,
        search: str | None = None,
    ) -> None:
        """Assign all entities of a type to an announcement (optionally filtered).
        `not_assigned` lists ids to exclude."""
        self._http.post(
            f"{self._audience_base(announcement_id)}/assign/all-{entity_type}",
            {
                "officeIds": office_ids,
                "departmentIds": department_ids,
                "notAssigned": not_assigned,
                "entityGroupIds": entity_group_ids,
                "search": search,
            },
        )

    def total_assigned(self, announcement_id: str) -> Any:
        """Total number of entities assigned to an announcement."""
        return self._http.get_data(f"{self._audience_base(announcement_id)}/total-assigned")

    def bulk_unassign(self, announcement_id: str, entity_type: str) -> None:
        """Bulk-unassign every entity of a type from an announcement."""
        self._http.delete(
            f"{_BASE}/companies/{self._config.company_id}/entity-announcement/announcements/bulk/"
            f"{announcement_id}/{entity_type}"
        )

    # --- Targeting / multi-company ---

    def departments(
        self, *, limit: int | None = None, page: int | None = None, search: str | None = None
    ) -> Paginated[dict[str, Any]]:
        """List departments available for announcement targeting (paginated)."""
        return self._paginated_rows(
            f"{_BASE}/companies/{self._config.company_id}/announcements/departments", _page(limit, page, search=search)
        )

    def offices(
        self, *, limit: int | None = None, page: int | None = None, search: str | None = None
    ) -> Paginated[dict[str, Any]]:
        """List offices available for announcement targeting (paginated)."""
        return self._paginated_rows(
            f"{_BASE}/companies/{self._config.company_id}/announcements/offices", _page(limit, page, search=search)
        )

    def group_companies(
        self, group_id: str, *, limit: int | None = None, page: int | None = None, search: str | None = None
    ) -> Paginated[dict[str, Any]]:
        """List the companies in a group (paginated)."""
        return self._paginated_rows(f"{_BASE}/groups/{group_id}/companies", _page(limit, page, search=search))

    def companies_details(self, company_ids: builtins.list[str]) -> Any:
        """Employees/offices/departments detail across the given companies."""
        return self._http.get_data(f"{_BASE}/announcements/companies/details", {"companyIds": company_ids})

    # --- Config ---

    def get_show_viewers(self) -> Any:
        """Whether announcement viewers are shown to the company (`{"enabled": bool}`)."""
        return self._http.get_data(
            f"{_BASE}/companies/{self._config.company_id}/configurations/show-viewers-announcement"
        )

    def set_show_viewers(self, enabled: bool) -> None:
        """Toggle whether announcement viewers are shown."""
        self._http.put(
            f"{_BASE}/companies/{self._config.company_id}/configurations/show-viewers-announcement",
            {"enabled": enabled},
        )

    def get_email_config(self) -> Any:
        """Get the announcement email-delivery configuration (v3 CoreContext)."""
        return self._http.get_data(
            f"{_CORE_BASE}/companies/{self._config.company_id}/configurations/announcement-send-by-email"
        )

    def set_email_config(
        self,
        *,
        enabled: bool,
        subject: str | None = None,
        company_name: str | None = None,
        company_logo_source: str | None = None,
        company_logo_custom_url: str | None = None,
        company_logo_size_px: int | None = None,
        sesame_logo_visible: bool | None = None,
        sesame_logo_size_px: int | None = None,
    ) -> None:
        """Set the announcement email-delivery configuration (v3 CoreContext).
        Sends JSON; a custom logo file is not uploaded here, pass
        `company_logo_custom_url` instead. `company_logo_source` is "default" or
        "custom"."""
        self._http.put(
            f"{_CORE_BASE}/companies/{self._config.company_id}/configurations/announcement-send-by-email",
            {
                "enabled": enabled,
                "subject": subject,
                "companyName": company_name,
                "companyLogoSource": company_logo_source,
                "companyLogoCustomUrl": company_logo_custom_url,
                "companyLogoSizePx": company_logo_size_px,
                "sesameLogoVisible": sesame_logo_visible,
                "sesameLogoSizePx": sesame_logo_size_px,
            },
        )

    # --- Helpers ---

    def _audience_base(self, announcement_id: str) -> str:
        return f"{_BASE}/companies/{self._config.company_id}/entity-announcement/announcements/{announcement_id}"

    def _paginated_rows(self, path: str, params: dict[str, Any]) -> Paginated[dict[str, Any]]:
        return Paginated[dict[str, Any]].model_validate(self._http.get(path, params))


class AnnouncementsModule:
    """Company announcements — list and view internal communications.
    Admin / back-office operations live under `admin`."""

    def __init__(self, http: HttpClient, config: ResolvedConfig) -> None:
        self._http = http
        self._config = config
        self.admin = AnnouncementsAdminModule(http, config)

    def list(self, *, limit: int | None = None) -> builtins.list[Announcement]:
        """List non-archived announcements, ordered by most recent."""
        data = self._http.get_data(f"{_BASE}/employee-announcements", self._employee_query(limit))
        return [Announcement.model_validate(item) for item in data]

    def list_small(self, *, limit: int | None = None) -> builtins.list[Announcement]:
        """List the employee's announcements in the compact "app" shape (a lighter
        payload than `list`; the variant the mobile app consumes)."""
        data = self._http.get_data(f"{_BASE}/employee-announcements-small", self._employee_query(limit))
        return [Announcement.model_validate(item) for item in data]

    def detail(self, announcement_id: str) -> Announcement:
        """Get announcement details by ID."""
        data = self._http.get_data(f"{_BASE}/announcements/{announcement_id}")
        return Announcement.model_validate(data)

    def mark_as_read(self, announcement_id: str) -> None:
        """Mark an announcement as read by the authenticated employee (sets the
        `iReadIt` flag). No-op on the backend for non-employee sessions."""
        self._http.post(f"{_BASE}/announcements/{announcement_id}/read")

    def get_email_config(self) -> Any:
        """Get the announcement email-delivery configuration.

        Deprecated: moved to `announcements.admin.get_email_config`."""
        return self.admin.get_email_config()

    def set_email_config(
        self,
        *,
        enabled: bool,
        subject: str | None = None,
        company_name: str | None = None,
        company_logo_source: str | None = None,
        company_logo_custom_url: str | None = None,
        company_logo_size_px: int | None = None,
        sesame_logo_visible: bool | None = None,
        sesame_logo_size_px: int | None = None,
    ) -> None:
        """Set the announcement email-delivery configuration.

        Deprecated: moved to `announcements.admin.set_email_config`."""
        self.admin.set_email_config(
            enabled=enabled,
            subject=subject,
            company_name=company_name,
            company_logo_source=company_logo_source,
            company_logo_custom_url=company_logo_custom_url,
            company_logo_size_px=company_logo_size_px,
            sesame_logo_visible=sesame_logo_visible,
            sesame_logo_size_px=sesame_logo_size_px,
        )

    @staticmethod
    def _employee_query(limit: int | None) -> dict[str, Any]:
        return {
            "limit": limit if limit is not None else 20,
            "orderBy": "sentAt desc",
            "archivedAt[null]": True,
        }
