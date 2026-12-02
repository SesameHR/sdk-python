"""Overrides merged into sesamehr/private/expense/ocr.py (same multipart shape as
ExpenseManagementModule.ocr_*: fields, `documents[]` files, `documents[<i>][source]`)."""

from typing import Any

from ..._unset import UNSET
from .._base import coalesce, encode, form_field, form_file, js_get


def _document_parts(files: Any, documents: Any) -> list[tuple[str, Any]]:
    parts = [form_file("documents[]", file) for file in files]
    parts += [form_field(f"documents[{index}][source]", js_get(doc, "source")) for index, doc in enumerate(documents)]
    return parts


def _draft_fields(company_id: Any, date_time: Any, optional: list[tuple[str, Any]]) -> list[tuple[str, Any]]:
    parts = [form_field("companyId", company_id), form_field("dateTime", date_time)]
    parts += [form_field(key, value) for key, value in optional if value is not UNSET]
    return parts


class ExpenseOcrModule:
    def extract(self, *args, **kwargs):
        parts = [form_field("companyId", coalesce(company_id, self._config.company_id))]
        return self._upload_parts("/ocr", parts + _document_parts(files, documents))

    def create(self, *args, **kwargs):
        parts = _draft_fields(coalesce(company_id, self._config.company_id), date_time, [("expenseProjectId", expense_project_id)])
        self._upload_parts("/ocr/create", parts + _document_parts(files, documents))

    def update(self, *args, **kwargs):
        optional = [("description", description), ("expenseProjectId", expense_project_id)]
        parts = _draft_fields(coalesce(company_id, self._config.company_id), date_time, optional)
        self._upload_parts(f"/ocr/update/{encode(expense_id)}", parts + _document_parts(files, documents))
