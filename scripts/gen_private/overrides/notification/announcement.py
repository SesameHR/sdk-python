"""Overrides merged into sesamehr/private/notification/announcement.py."""

from .._base import encode, form_file


class NotificationAnnouncementModule:
    def attach_image(self, *args, **kwargs):
        self._upload_parts(f"/announcements/{encode(announcement_id)}/image", [form_file("image", image, file_name)])
