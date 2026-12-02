"""Overrides merged into sesamehr/private/market_place/emendu.py."""

from ..._unset import UNSET
from .._base import parse


class EmenduModule:
    def get_required_documents(self, *args, **kwargs):
        if _params is UNSET:
            return parse(list[EmenduRequiredDocument], self._get_data("/emendu/organizations/onboarding/documents"))
        query = dict(_params)
        if isinstance(is_legal_representative, bool):
            query["isLegalRepresentative"] = "true" if is_legal_representative else "false"
        return parse(list[EmenduRequiredDocument], self._get_data("/emendu/organizations/onboarding/documents", query))
