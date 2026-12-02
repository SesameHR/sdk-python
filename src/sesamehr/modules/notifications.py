from __future__ import annotations

import builtins
from typing import Any

from .._base import SesameModel
from ..config import ResolvedConfig
from ..errors import SesameApiError
from ..http import HttpClient

_PUSH_ENDPOINT = "/private/notification/v1/external-push-notifications"


class NotificationEntry(SesameModel):
    """A notification from the session user's inbox panel (`NotificationWithEntityView`)."""

    id: str | None = None
    title: str | None = None
    content: str | None = None
    # Read status (e.g. `read` / `unread`).
    status: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    company_id: str | None = None
    company_name: str | None = None
    company_icon: str | None = None
    # The entity that received the notification.
    notified_entity_reference: Any = None
    # The entity/event that triggered it (announcement, evaluation, dayOff, ...).
    trigger_entity_reference: Any = None


def _inbox_query(
    status: str | None,
    trigger_entity_reference_type: str | None,
    title: str | None,
    page: int | None,
    items_per_page: int | None,
    params: dict[str, Any] | None,
) -> dict[str, Any]:
    """The TS SDK forwards its `ListNotificationsParams` object as the query; the
    typed filters are its known keys, `params` carries the operator variants
    (`triggerEntityReferenceType[in]`, `title[in]`, `title[notIn]`)."""
    known = {
        "status": status,
        "triggerEntityReferenceType": trigger_entity_reference_type,
        "title": title,
        "page": page,
        "itemsPerPage": items_per_page,
    }
    return {**(params or {}), **{key: value for key, value in known.items() if value is not None}}


class NotificationsModule:
    """Notifications — send push notifications to the Sesame HR mobile app and
    read the session user's notification inbox."""

    def __init__(self, http: HttpClient, config: ResolvedConfig) -> None:
        self._http = http
        self._config = config

    def send_push(self, *, employee_id: str, title: str, message: str, application_id: str) -> bool:
        """Send a push notification to an employee's Sesame HR mobile app.
        Returns True on success, False on API error (graceful failure)."""
        try:
            self._http.post(
                _PUSH_ENDPOINT,
                {
                    "employeeId": employee_id,
                    "title": title,
                    "message": message,
                    "clickAction": "ApiPushNotificationSent",
                    "clickActionPayload": {
                        "id": application_id,
                        "employeeId": "",
                    },
                },
            )
            return True
        except SesameApiError:
            return False

    # --- Inbox / notification panel (GET /api/v3/notifications) ---

    def list(
        self,
        *,
        status: str | None = None,
        trigger_entity_reference_type: str | None = None,
        title: str | None = None,
        page: int | None = None,
        items_per_page: int | None = None,
        params: dict[str, Any] | None = None,
    ) -> builtins.list[NotificationEntry]:
        """GET `/api/v3/notifications` — the notifications received by the session
        user (newest first, paginated). Always scoped to the current user; there
        is no server-side date filter."""
        query = _inbox_query(status, trigger_entity_reference_type, title, page, items_per_page, params)
        data = self._http.get_data("/api/v3/notifications", query)
        return [NotificationEntry.model_validate(item) for item in data]

    def payroll(
        self,
        *,
        status: str | None = None,
        trigger_entity_reference_type: str | None = None,
        title: str | None = None,
        page: int | None = None,
        items_per_page: int | None = None,
        params: dict[str, Any] | None = None,
    ) -> builtins.list[NotificationEntry]:
        """GET `/api/v3/notifications-payroll` — the session user's payroll notifications."""
        query = _inbox_query(status, trigger_entity_reference_type, title, page, items_per_page, params)
        data = self._http.get_data("/api/v3/notifications-payroll", query)
        return [NotificationEntry.model_validate(item) for item in data]

    def get(self, notification_id: str) -> NotificationEntry:
        """GET `/api/v3/notifications/{notification_id}` — a single notification."""
        data = self._http.get_data(f"/api/v3/notifications/{notification_id}")
        return NotificationEntry.model_validate(data)

    def mark_as_read(self, notification_id: str) -> None:
        """PATCH `/api/v3/notifications/{notification_id}` — mark one notification as read."""
        self._http.patch(f"/api/v3/notifications/{notification_id}")

    def mark_all_as_read(self) -> None:
        """PATCH `/api/v3/notifications` — mark all of the session user's notifications as read."""
        self._http.patch("/api/v3/notifications")
