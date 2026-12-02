from collections.abc import Sequence
from typing import Any

import httpx

from ._fetch import connection_error, safe_json
from .config import ResolvedConfig, tenant_headers
from .errors import SesameApiError
from .retry import with_retry
from .types import js_string


# httpx types query pairs with an invariant list of primitives; values are
# always str here, but the annotation has to match httpx's.
_QueryValue = str | int | float | bool | None


def _build_params(params: dict[str, Any] | None) -> list[tuple[str, _QueryValue]] | None:
    """Query string building, matching the TS SDK's URLSearchParams: skip None,
    arrays appended as `key[]`, scalars `set` (replacing an earlier pair with
    the same name), values stringified like JS `String()`."""
    if not params:
        return None
    items: list[tuple[str, _QueryValue]] = []
    for key, value in params.items():
        if value is None:
            continue
        if isinstance(value, (list, tuple)):
            items.extend((f"{key}[]", js_string(item)) for item in value)
        else:
            _search_params_set(items, str(key), js_string(value))
    return items or None


def _search_params_set(items: list[tuple[str, _QueryValue]], name: str, value: str) -> None:
    """`URLSearchParams.set`: overwrite the first pair named `name` and drop
    the others, or append when there is none."""
    first = next((index for index, (key, _) in enumerate(items) if key == name), None)
    if first is None:
        items.append((name, value))
        return
    items[first] = (name, value)
    items[first + 1 :] = [item for item in items[first + 1 :] if item[0] != name]


def _drop_none(value: Any) -> Any:
    """JSON.stringify drops `undefined` values; mirror that by dropping None."""
    if isinstance(value, dict):
        return {key: _drop_none(item) for key, item in value.items() if item is not None}
    if isinstance(value, list):
        return [_drop_none(item) for item in value]
    return value


class HttpClient:
    def __init__(self, config: ResolvedConfig, client: httpx.Client) -> None:
        self._config = config
        self._client = client

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return self._request("GET", path, params=params)

    def get_data(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """GET and unwrap the { data: ... } response."""
        return self.get(path, params)["data"]

    def get_array_buffer(self, path: str, params: dict[str, Any] | None = None) -> bytes:
        """GET a binary payload (e.g. an `.xlsx` export) as raw bytes.
        Error responses are still parsed as JSON into a SesameApiError."""
        url = f"{self._config.base_url}{path}"
        headers = {
            "Authorization": f"Bearer {self._config.token}",
            "Accept": "*/*",
            **tenant_headers(self._config),
        }
        query = _build_params(params)
        return with_retry(lambda: self._send("GET", url, headers=headers, params=query, raw=True))

    def post(self, path: str, body: Any = None, *, drop_none: bool = True) -> Any:
        return self._request("POST", path, body=body, drop_none=drop_none)

    def post_data(self, path: str, body: Any = None, *, drop_none: bool = True) -> Any:
        """POST and unwrap the { data: ... } response."""
        return self.post(path, body, drop_none=drop_none)["data"]

    def put(self, path: str, body: Any = None, *, drop_none: bool = True) -> Any:
        return self._request("PUT", path, body=body, drop_none=drop_none)

    def put_data(self, path: str, body: Any = None, *, drop_none: bool = True) -> Any:
        """PUT and unwrap the { data: ... } response."""
        return self.put(path, body, drop_none=drop_none)["data"]

    def patch(self, path: str, body: Any = None, *, drop_none: bool = True) -> Any:
        return self._request("PATCH", path, body=body, drop_none=drop_none)

    def patch_data(self, path: str, body: Any = None, *, drop_none: bool = True) -> Any:
        """PATCH and unwrap the { data: ... } response."""
        return self.patch(path, body, drop_none=drop_none)["data"]

    def delete(self, path: str, body: Any = None, *, drop_none: bool = True) -> Any:
        return self._request("DELETE", path, body=body, drop_none=drop_none)

    def upload(
        self,
        path: str,
        *,
        data: dict[str, Any] | None = None,
        files: dict[str, Any] | Sequence[tuple[str, Any]] | None = None,
        method: str = "POST",
    ) -> Any:
        """Send multipart/form-data (POST by default; PUT/PATCH like the TS
        `upload(path, formData, method)`). `files` follows the httpx convention:
        {"document": file} or {"document": (filename, file)}."""
        url = f"{self._config.base_url}{path}"
        headers = {
            "Authorization": f"Bearer {self._config.token}",
            "Accept": "application/json",
            **tenant_headers(self._config),
        }
        # FormData in the TS SDK always produces multipart, even with no binary
        # part — mirror that by encoding plain fields as multipart fields when
        # there is no file (httpx would otherwise fall back to urlencoded).
        if not files:
            files = {key: (None, js_string(value)) for key, value in (data or {}).items()}
            data = None
        return with_retry(lambda: self._send(method, url, headers=headers, data=data, files=files))

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        params: dict[str, Any] | None = None,
        drop_none: bool = True,
    ) -> Any:
        """`drop_none=True` mirrors JSON.stringify dropping `undefined` in the
        hand-written modules, where None means "not given". The private API
        modules pass `drop_none=False`: they omit unset arguments themselves
        (see `sesamehr._unset.UNSET`) and an explicit None is sent as JSON null,
        like a TS caller passing `null`."""
        url = f"{self._config.base_url}{path}"
        headers = {
            "Authorization": f"Bearer {self._config.token}",
            "Accept": "application/json",
            **tenant_headers(self._config),
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        json_body = (_drop_none(body) if drop_none else body) if body is not None else None
        query = _build_params(params)
        return with_retry(lambda: self._send(method, url, headers=headers, params=query, json_body=json_body))

    def _send(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        params: list[tuple[str, _QueryValue]] | None = None,
        json_body: Any = None,
        data: dict[str, Any] | None = None,
        files: dict[str, Any] | Sequence[tuple[str, Any]] | None = None,
        raw: bool = False,
    ) -> Any:
        try:
            response = self._client.request(
                method, url, headers=headers, params=params, json=json_body, data=data, files=files
            )
            if not response.is_success:
                raise SesameApiError(response.status_code, safe_json(response))
            if raw:
                return response.content
            if not response.content:
                return None
            return response.json()
        except SesameApiError:
            raise
        except Exception as exc:
            raise connection_error(exc) from exc
