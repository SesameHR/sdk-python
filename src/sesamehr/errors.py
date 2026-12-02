from typing import Any, TypedDict

from .types import js_entries, js_string


class SesameError(Exception):
    """Base error for the Sesame SDK."""

    def __init__(self, message: str, status: int | None = None, response: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.response = response


class SesameValidationError(TypedDict):
    """A single field-level violation, normalized from the backend's 422 payload.

    The backend serializes validation failures as an object map keyed by the
    Symfony property path (`HttpJsonResponseFactory::errorJson()` +
    `ValidationException::errors()`), e.g.
    `{"error": {"status": 422, "message": "Unprocessable entity",
                "errors": {"companyId": ["This value should not be null."]}}}`.

    `field` is the dotted path (`items[0][name]` becomes `items.0.name`);
    `message` is the violation, already translated by the backend.
    """

    field: str
    message: str


# Cap so a bulk-validation failure cannot produce an unreadable message.
_MAX_MESSAGE_FIELD_ERRORS = 10


class SesameApiError(SesameError):
    """The API responded with a non-2xx status.

    `errors` holds the error details from the response body: one
    `SesameValidationError` dict per field violation when the body carries the
    backend's validation object map, the array verbatim when it carries a
    genuine array, and `[]` otherwise.
    """

    def __init__(self, status: int, body: Any) -> None:
        errors = _extract_errors(body)
        super().__init__(_append_field_errors(_extract_message(body, status), errors), status, body)
        self.errors: list[Any] = errors


class SesameConnectionError(SesameError):
    """Network-level failure: DNS, connect, timeout, or unparseable response."""

    def __init__(self, cause: str, *, is_timeout: bool = False) -> None:
        super().__init__(f"Connection failed: {cause}")
        self.is_timeout = is_timeout


def _extract_message(body: Any, status: int) -> str:
    """Extract the error message trying multiple paths, matching
    the pattern from SesameApiException.php."""
    if not isinstance(body, dict):
        return f"Sesame API error: HTTP {status}"

    # 1. Nested: body.error.message
    error = body.get("error")
    if isinstance(error, dict) and "message" in error:
        return _normalize_message(error["message"])

    # 2. Flat: body.message -> body.error -> body.error_description
    for key in ("message", "error", "error_description"):
        if body.get(key) is not None:
            return _normalize_message(body[key])

    return f"Sesame API error: HTTP {status}"


def _append_field_errors(base: str, errors: list[Any]) -> str:
    """Surface field violations in the message itself; without this a 422 reads
    as a bare "Unprocessable entity". Like TS, every `{field: str, message: str}`
    entry counts, including ones from a body that carried a genuine array."""
    field_errors = [entry for entry in errors if _is_validation_error(entry)]
    if not field_errors:
        return base

    shown = field_errors[:_MAX_MESSAGE_FIELD_ERRORS]
    parts = [f"{entry['field']}: {entry['message']}" for entry in shown]
    omitted = len(field_errors) - len(shown)
    if omitted > 0:
        parts.append(f"(+{omitted} more)")
    return f"{base}: {', '.join(parts)}"


def _is_validation_error(value: Any) -> bool:
    return isinstance(value, dict) and isinstance(value.get("field"), str) and isinstance(value.get("message"), str)


def _extract_errors(body: Any) -> list[Any]:
    if not isinstance(body, dict):
        return []
    error = body.get("error")
    errors = error["errors"] if isinstance(error, dict) and "errors" in error else body.get("errors")
    if errors is None:
        return []

    # A genuine array passes through verbatim.
    if isinstance(errors, list):
        return errors

    # The backend's 422 map ({field: ["message", ...]}) is flattened to entries.
    if isinstance(errors, dict):
        out: list[Any] = []
        _collect_field_errors(errors, "", out)
        return out

    return []


def _collect_field_errors(value: Any, path: str, out: list[Any]) -> None:
    """Walk the property-path map, flattening nested paths to dotted `field`
    keys. A leaf list of strings is several messages for the same field; a list
    of objects (the `items[0][name]` form) indexes into the path."""
    if isinstance(value, str):
        out.append(SesameValidationError(field=path, message=value))
        return

    if isinstance(value, list):
        for index, item in enumerate(value):
            if isinstance(item, str):
                out.append(SesameValidationError(field=path, message=item))
            else:
                _collect_field_errors(item, f"{path}.{index}" if path else str(index), out)
        return

    if isinstance(value, dict):
        for key, child in js_entries(value):
            _collect_field_errors(child, f"{path}.{key}" if path else key, out)
        return

    if value is not None:
        out.append(SesameValidationError(field=path, message=js_string(value)))


def _normalize_message(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return _flatten_list(value)
    return js_string(value)


def _flatten_list(items: list[Any]) -> str:
    parts: list[str] = []
    for item in items:
        if isinstance(item, str):
            parts.append(item)
        elif isinstance(item, list):
            parts.append(_flatten_list(item))
        elif item is not None:
            parts.append(js_string(item))
    return ", ".join(part for part in parts if part)
