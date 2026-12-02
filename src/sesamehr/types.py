import math
from typing import Any, Generic, TypeVar

from pydantic import Field

from ._base import SesameModel

T = TypeVar("T")


class PaginationMeta(SesameModel):
    total: int = 0
    page: int = 1
    last_page: int = 1
    per_page: int = 0


class Paginated(SesameModel, Generic[T]):
    """Paginated response from the Sesame REST API."""

    data: list[T] = Field(default_factory=list)
    meta: PaginationMeta = Field(default_factory=PaginationMeta)


def employee_filter(employee: str | None) -> list[dict]:
    """Build where conditions for the employee filter.

    If the value contains @, filters by exact email. Otherwise by name LIKE.
    """
    if not employee:
        return []
    if "@" in employee:
        return [{"field": "core_context_employee.email", "operator": "=", "value": employee}]
    return [{"field": "core_context_employee.name", "operator": "LIKE", "value": f"%{employee}%"}]


def js_string(value: Any) -> str:
    """Internal: stringify a JSON value the way JavaScript's `String()` does.

    The TS SDK builds query strings and error messages with `String(value)`;
    Python's `str()` differs on booleans (`True`), null (`None`), integral floats
    (`1.0`) and containers, so both SDKs would send/raise different text.
    """
    if isinstance(value, str):
        return value
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if math.isnan(value):
            return "NaN"
        if math.isinf(value):
            return "Infinity" if value > 0 else "-Infinity"
        if value.is_integer() and abs(value) < 1e21:
            return str(int(value))
        return repr(value)
    if isinstance(value, (list, tuple)):
        # Array.prototype.toString: join with ",", null/undefined become "".
        return ",".join("" if item is None else js_string(item) for item in value)
    if isinstance(value, dict):
        return "[object Object]"
    return str(value)


def js_entries(value: dict[str, Any]) -> list[tuple[str, Any]]:
    """Internal: `Object.entries` order for a parsed JSON object.

    JavaScript lists integer-like keys first, in ascending numeric order, then
    the remaining keys in insertion order. Python dicts keep insertion order
    only, so `{"b": …, "1": …}` would be walked in a different order.
    """
    indexed: list[tuple[int, str, Any]] = []
    named: list[tuple[str, Any]] = []
    for key, item in value.items():
        key_str = str(key)
        if _is_array_index(key_str):
            indexed.append((int(key_str), key_str, item))
        else:
            named.append((key_str, item))
    indexed.sort(key=lambda entry: entry[0])
    return [(key, item) for _, key, item in indexed] + named


def _is_array_index(key: str) -> bool:
    if not key.isascii() or not key.isdigit():
        return False
    return str(int(key)) == key and int(key) < 2**32 - 1
