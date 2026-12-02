"""Overrides merged into sesamehr/private/expense/expense.py.

The expense endpoints that take files are multipart: fields in the same order as the TS
`FormData`, then one `documents[]` part per file, then `documents[<i>][source]` per
descriptor (zipped with the files by index).
"""

import json
from typing import Any

from ..._unset import UNSET
from .._base import coalesce, encode, form_field, form_file, js_get, parse


def _document_parts(files: Any, documents: Any) -> list[tuple[str, Any]]:
    parts = [form_file("documents[]", file) for file in files]
    parts += [form_field(f"documents[{index}][source]", js_get(doc, "source")) for index, doc in enumerate(documents)]
    return parts


def _expense_fields(params: dict[str, Any], company_id: Any) -> list[tuple[str, Any]]:
    """TS `appendExpenseFields`: required fields always (even if missing, as `undefined`)."""
    parts = [form_field("companyId", company_id)]
    for key in ("concept", "category", "totalInCents", "currency", "dateTime", "paidBy"):
        parts.append(form_field(key, params.get(key, UNSET)))
    for key in ("paymentMethod", "description", "status", "ticketLost", "mileage"):
        if key in params:
            parts.append(form_field(key, params[key]))
    if "routes" in params:
        parts.append(form_field("routes", json.dumps(params["routes"], separators=(",", ":"), ensure_ascii=False)))
    for key in ("cif", "serialNumber"):
        if key in params:
            parts.append(form_field(key, params[key]))
    if "aiMetadata" in params:
        parts.append(form_field("aiMetadata", json.dumps(params["aiMetadata"], separators=(",", ":"), ensure_ascii=False)))
    if "expenseProjectId" in params:
        parts.append(form_field("expenseProjectId", params["expenseProjectId"]))
    return parts


def _draft_fields(company_id: Any, date_time: Any, optional: list[tuple[str, Any]]) -> list[tuple[str, Any]]:
    """OCR draft create/update: companyId, dateTime, then the optional fields that are set."""
    parts = [form_field("companyId", company_id), form_field("dateTime", date_time)]
    parts += [form_field(key, value) for key, value in optional if value is not UNSET]
    return parts


class ExpenseManagementModule:
    def create(self, *args, **kwargs):
        parts = _expense_fields(_params, coalesce(company_id, self._config.company_id))
        parts += _document_parts(files, documents)
        return parse(CreatedExpense, js_get(self._upload_parts("/expenses", parts), "data"))

    def upload_document(self, *args, **kwargs):
        response = self._upload_parts(f"/expenses/{encode(expense_id)}/documents", [form_file("document", file)])
        return parse(UploadedExpenseDocument, js_get(response, "data"))

    def ocr_extract(self, *args, **kwargs):
        parts = [form_field("companyId", coalesce(company_id, self._config.company_id))]
        return self._upload_parts("/ocr", parts + _document_parts(files, documents))

    def ocr_create(self, *args, **kwargs):
        parts = _draft_fields(coalesce(company_id, self._config.company_id), date_time, [("expenseProjectId", expense_project_id)])
        self._upload_parts("/ocr/create", parts + _document_parts(files, documents))

    def ocr_update(self, *args, **kwargs):
        optional = [("description", description), ("expenseProjectId", expense_project_id)]
        parts = _draft_fields(coalesce(company_id, self._config.company_id), date_time, optional)
        self._upload_parts(f"/ocr/update/{encode(expense_id)}", parts + _document_parts(files, documents))
