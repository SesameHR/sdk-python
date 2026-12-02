"""Overrides merged into sesamehr/private/schedule/company_shift.py.

`def name(self, *args, **kwargs):` keeps the generated signature, docstring and keyword
dicts (`_params`), and replaces only the body.
"""

from ..._unset import UNSET
from .._base import encode, parse


class CompanyShiftModule:
    def list(self, *args, **kwargs):
        # TS overloads `list(companyId, params?)` / `list(companyId, month, params?)` and tells
        # them apart with `typeof`; in Python `month` is simply an optional argument.
        suffix = "" if month is UNSET else f"/{encode(month)}"
        return parse(Paginated[Shift], self._get(f"/companies/{encode(company_id)}/shifts{suffix}", _params))
