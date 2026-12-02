"""Overrides merged into sesamehr/private/schedule/day_off_request.py."""

from ..._unset import UNSET
from .._base import parse


class DayOffRequestModule:
    def mandatory_document(self, *args, **kwargs):
        # `withDocuments` is sent as '1' when truthy-ish (true / '1' / 'true'); any other
        # value drops the key, as TS does.
        query = _params
        if _params is not UNSET and with_documents is not UNSET:
            rest = {key: value for key, value in _params.items() if key != "withDocuments"}
            wants = with_documents is True or with_documents == "1" or with_documents == "true"
            query = {**rest, "withDocuments": "1"} if wants else rest
        return parse(DayOffMandatoryDocuments, self._get_data("/day-off-requests/mandatory-document", query))
