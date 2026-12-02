"""Overrides merged into sesamehr/private/contract/contract.py."""

from .._base import encode


class ContractPrivateModule:
    def create_configuration_unassigned_block(self, *args, **kwargs):
        # TS: `.then(r => r && typeof r === 'object' && 'data' in r ? r.data : undefined)`.
        response = self._post(f"/configuration/compensation/{encode(compensation_id)}/unassigned-blocks", _params)
        return response["data"] if isinstance(response, dict) and "data" in response else None
