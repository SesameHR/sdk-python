"""Sentinel for "argument not given", distinct from an explicit None.

The TS SDK serializes with JSON.stringify, which drops `undefined` keys but
keeps `null`. Generated private API methods default optional arguments to
UNSET and leave them out of the request; a caller passing None sends JSON null.
"""

from typing import Any, Final


class _Unset:
    __slots__ = ()

    def __repr__(self) -> str:
        return "UNSET"

    def __bool__(self) -> bool:
        return False


UNSET: Final[Any] = _Unset()


def omit_unset(values: dict[str, Any]) -> dict[str, Any]:
    """Drop the UNSET entries of a body/query dict (one level, like JS keys)."""
    return {key: value for key, value in values.items() if value is not UNSET}
