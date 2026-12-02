"""Override for sesamehr/private/list_filters.py: `joinListFilters` (a TS function, not a module).

Wire form of the backend's list filters (`BaseQueryParams` `[in]` / `[notIn]` operators).
HttpClient serializes a list as `key[]=a&key[]=b`; the backend's tests and repositories,
and the MCP, use a comma-separated string, so the SDK sends CSV.
"""

from typing import Any

from .._unset import UNSET
from ._base import js_string


def _join_item(item: Any) -> str:
    # Array.prototype.join: null/undefined become empty strings, the rest String(item).
    if item is None or item is UNSET:
        return ""
    return js_string(item)


def join_list_filters(params: dict[str, Any]) -> dict[str, Any]:
    """Join the list values of `[in]` / `[notIn]` keys into the CSV string the backend expects.

    Any other key, and any non-list value, is forwarded untouched; the input is not mutated.
    An empty list becomes `''`.
    """
    query: dict[str, Any] = {}
    for key, value in params.items():
        is_list_filter = key.endswith("[in]") or key.endswith("[notIn]")
        if is_list_filter and isinstance(value, (list, tuple)):
            query[key] = ",".join(_join_item(item) for item in value)
        else:
            query[key] = value
    return query
