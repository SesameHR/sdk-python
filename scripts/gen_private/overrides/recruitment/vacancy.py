"""Overrides merged into sesamehr/private/recruitment/vacancy.py."""

from .._base import encode, form_file


class VacancyModule:
    def attach_image(self, *args, **kwargs):
        self._upload_parts(f"/vacancies/{encode(vacancy_id)}/image", [form_file("image", image, file_name)])
