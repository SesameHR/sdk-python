"""Overrides merged into sesamehr/private/community/moderation_alert.py."""

from .._base import encode, parse


class CommunityModerationAlertModule:
    def content(self, *args, **kwargs):
        # The backend returns a one-element array; TS returns `data[0]`.
        data = self._get_data(f"/moderation/alerts/{encode(alert_id)}/content")
        return parse(ModerationAlertContent, data[0] if isinstance(data, list) and data else None)
