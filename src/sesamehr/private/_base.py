"""Base class and runtime helpers for the Private API modules
(`/private/<context>/v<n>` on `back-{region}.sesametime.com`).

`PrivateApiModule` mirrors `PrivateApiModule` in the TS SDK (`src/modules/private-base.ts`):
it only prefixes every request with the context's `base_path`. Auth, retries, error
mapping, query-string building and `{ data }` unwrapping stay in HttpClient.

Bodies are sent with `drop_none=False`: generated methods omit unset arguments with
`omit_unset`, and an explicit None goes out as JSON null, as in TS. `UNSET` reaching a
helper (an optional argument the caller left out) means "no body / no query", like
`undefined` in TS.

The other helpers here are what the generated code (scripts/gen_private) translates
small JS idioms into: `encodeURIComponent`, `String()`, `??`, `obj?.key`, and the
`as T` cast of a response (`parse`, lenient pydantic models).
"""

from __future__ import annotations

import math
from functools import lru_cache
from typing import IO, TYPE_CHECKING, Annotated, Any, ClassVar, TypeVar, Union
from urllib.parse import quote

from pydantic import ConfigDict, GetCoreSchemaHandler, TypeAdapter, ValidationError
from pydantic_core import core_schema

from .._base import SesameModel
from .._unset import UNSET

if TYPE_CHECKING:
    from ..config import ResolvedConfig
    from ..http import HttpClient

T = TypeVar("T")

FileContent = Union[bytes, IO[bytes], tuple[str, Union[bytes, IO[bytes]]]]
"""A file to upload (the TS SDK takes a `Blob`/`File`): raw bytes, a binary file object,
or a `(filename, content)` pair to name it, as httpx accepts."""


def js_string(value: object) -> str:
    """`String(value)` in JS: `true`/`false`, `null`/`undefined`, integral floats without `.0`."""
    if value is UNSET:
        return "undefined"
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and math.isfinite(value) and value.is_integer():
        return str(int(value))
    return str(value)


def encode(value: object) -> str:
    """`encodeURIComponent(value)` for a path segment."""
    return quote(js_string(value), safe="-_.!~*'()")


def is_nullish(value: object) -> bool:
    """`value == null` in JS: `undefined` (UNSET) or `null` (None)."""
    return value is None or value is UNSET


def coalesce(value: Any, fallback: Any) -> Any:
    """`value ?? fallback`."""
    return fallback if is_nullish(value) else value


def js_get(obj: Any, key: str) -> Any:
    """`obj?.key` on a JSON value: UNSET when `obj` has no such key or is not an object."""
    if isinstance(obj, dict):
        return obj.get(key, UNSET)
    return UNSET


class _LenientMarker:
    """Accept the declared type, and anything else as is.

    TS casts responses (`as T`) without checking them; a field the backend fills with
    an unexpected shape (PHP's `[]` for an empty map, a number where TS says string)
    must not make the call fail. Values that match are validated into models.
    """

    def __get_pydantic_core_schema__(self, source: Any, handler: GetCoreSchemaHandler) -> core_schema.CoreSchema:
        return core_schema.union_schema([handler(source), core_schema.any_schema()])


if TYPE_CHECKING:
    Lenient = Annotated[T, "lenient"]
else:
    Lenient = Annotated[T, _LenientMarker()]


class PrivateModel(SesameModel):
    """Base of the generated response models: every field optional, unknown fields kept."""

    model_config = ConfigDict(protected_namespaces=())


@lru_cache(maxsize=None)
def _adapter(tp: Any) -> TypeAdapter[Any]:
    return TypeAdapter(tp)


def parse(tp: Any, value: Any) -> Any:
    """Validate a response into `tp` (a model, `list[Model]`, …), like the TS `as T` cast.

    A payload that does not fit the declared shape is returned unchanged rather than
    rejected, as TS would return it.
    """
    if value is None or value is UNSET:
        return None
    try:
        adapter = _adapter(tp)
    except TypeError:  # unhashable type expression
        adapter = TypeAdapter(tp)
    try:
        return adapter.validate_python(value)
    except ValidationError:
        return value


def _given(value: Any) -> Any:
    return None if value is UNSET else value


def _data(response: Any) -> Any:
    """`response.data` of a `{ data }` envelope; None when absent (TS: `undefined`)."""
    return response.get("data") if isinstance(response, dict) else None


class PrivateApiModule:
    base_path: ClassVar[str]

    def __init__(self, http: HttpClient, config: ResolvedConfig) -> None:
        self._http = http
        self._config = config

    def _path(self, suffix: str = "") -> str:
        return f"{self.base_path}{suffix}"

    def _get(self, suffix: str, params: Any = None) -> Any:
        return self._http.get(self._path(suffix), _given(params))

    def _get_data(self, suffix: str, params: Any = None) -> Any:
        return _data(self._http.get(self._path(suffix), _given(params)))

    def _get_array_buffer(self, suffix: str, params: Any = None) -> bytes:
        return self._http.get_array_buffer(self._path(suffix), _given(params))

    def _post(self, suffix: str, body: Any = None) -> Any:
        return self._http.post(self._path(suffix), _given(body), drop_none=False)

    def _post_data(self, suffix: str, body: Any = None) -> Any:
        return _data(self._http.post(self._path(suffix), _given(body), drop_none=False))

    def _put(self, suffix: str, body: Any = None) -> Any:
        return self._http.put(self._path(suffix), _given(body), drop_none=False)

    def _put_data(self, suffix: str, body: Any = None) -> Any:
        return _data(self._http.put(self._path(suffix), _given(body), drop_none=False))

    def _patch(self, suffix: str, body: Any = None) -> Any:
        return self._http.patch(self._path(suffix), _given(body), drop_none=False)

    def _patch_data(self, suffix: str, body: Any = None) -> Any:
        return _data(self._http.patch(self._path(suffix), _given(body), drop_none=False))

    def _del(self, suffix: str, body: Any = None) -> Any:
        return self._http.delete(self._path(suffix), _given(body), drop_none=False)

    def _upload_parts(self, suffix: str, parts: list[tuple[str, Any]]) -> Any:
        """POST multipart/form-data with the parts in this exact order, like a TS `FormData`
        (repeated names allowed). Text fields are `(name, (None, text))`, files
        `(name, content)` or `(name, (filename, content))`."""
        return self._http.upload(self._path(suffix), files=parts)


def form_field(name: str, value: Any) -> tuple[str, Any]:
    """`formData.append(name, value)` for a non-file value (stringified like JS)."""
    return (name, (None, js_string(value)))


def form_file(name: str, content: FileContent, filename: Any = None) -> tuple[str, Any]:
    """`formData.append(name, blob[, filename])`; an empty filename is ignored, as in TS."""
    return (name, (filename, content) if filename else content)
