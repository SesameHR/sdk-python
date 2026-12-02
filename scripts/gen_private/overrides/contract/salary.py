"""Overrides merged into sesamehr/private/contract/salary.py."""

from .._base import coalesce, encode, js_get, parse


class ContractSalaryModule:
    def changes(self, *args, **kwargs):
        # `companyId` picks the path segment (default: the configured company) and is not
        # sent in the query.
        query = {key: value for key, value in _params.items() if key != "companyId"}
        company = coalesce(company_id, self._config.company_id)
        return parse(
            Paginated[SalaryChangeView],
            self._get(f"/companies/{encode(company)}/salaries/changes", query),
        )

    def active_currencies(self, *args, **kwargs):
        # Rows may be bare codes or `{ currency }`; `data: null` (no company) becomes [].
        data = self._get_data("/salaries/types-of-currencies")
        if not isinstance(data, list):
            return []
        codes = [row if isinstance(row, str) else js_get(row, "currency") for row in data]
        return [code for code in codes if isinstance(code, str) and len(code) > 0]
