from typing import Any, Union

import httpx
from pydantic import Field

from ._base import SesameModel
from ._fetch import connection_error, safe_json
from .config import DEFAULT_BI_BASE_URL, ResolvedConfig, tenant_headers
from .errors import SesameApiError, SesameError
from .retry import with_retry

# The gateway sends a report-query without this header down its legacy v1 route,
# which only has upstreams for some regions (eu1, eu2): every other region gets
# a 5xx. The v2 route serves every region and wraps the rows in {data, meta}.
_BI_VERSION = "2"


class BiSelectField(SesameModel):
    field: str
    aggregate: str | None = None
    alias: str | None = None
    format: str | None = None


class BiWhereCondition(SesameModel):
    field: str
    operation: str | None = None
    operator: str | None = None
    value: Union[bool, int, float, str, list[str], None] = None


class BiOrderBy(SesameModel):
    field: str
    direction: str | None = None


class BiQuery(SesameModel):
    from_: str = Field(alias="from")
    select: list[BiSelectField]
    where: list[BiWhereCondition] = Field(default_factory=list)
    group_by: list[str] = Field(default_factory=list)
    order_by: list[BiOrderBy] = Field(default_factory=list)
    limit: int = 50
    offset: int = 0


def _build_body(query: BiQuery) -> dict[str, Any]:
    # The BI endpoint expects explicit nulls, so this body is sent as-is
    # (no None-dropping like the REST client does).
    return {
        "from": query.from_,
        "select": [
            {
                "field": item.field,
                "aggregate": item.aggregate,
                "alias": item.alias,
                "placeholder": None,
                "format": item.format,
            }
            for item in query.select
        ],
        "where": [_normalize_where(condition) for condition in query.where],
        "group_by": query.group_by,
        "order_by": [{"field": item.field, "direction": item.direction if item.direction is not None else "ASC"} for item in query.order_by],
        "limit": query.limit,
        "offset": query.offset,
        "periodicity": None,
        "period_from": None,
        "period_to": None,
    }


def _normalize_where(condition: BiWhereCondition) -> dict[str, Any]:
    normalized: dict[str, Any] = {"field": condition.field}
    if condition.operation:
        normalized["operation"] = condition.operation
    if condition.operator:
        normalized["operator"] = condition.operator
        if condition.value is not None:
            normalized["value"] = condition.value
    return normalized


class BiClient:
    def __init__(self, config: ResolvedConfig, client: httpx.Client) -> None:
        self._config = config
        self._client = client

    def query(self, query: BiQuery | dict[str, Any]) -> list[dict[str, Any]]:
        """Run a report-query and return its rows (unwrapped from the v2
        `{data, meta}` envelope; see `_unwrap_rows`)."""
        return _unwrap_rows(self.query_raw(query))

    def query_raw(self, query: BiQuery | dict[str, Any]) -> Any:
        """Run a report-query and return the parsed JSON body untouched: the v2
        `{data, meta}` envelope (or a v1 bare list). This is what TS
        `BiClient.query` returns; callers that need `meta` (e.g. `hasMore`)
        unwrap it themselves. Same URL, body, headers, retry and dev guard as
        `query`."""
        # In development, BI is blocked only while pointing at the production
        # gateway: an explicit bi_base_url (e.g. gateway-sqx) is a deliberate
        # opt-in to a dev gateway, so the query goes through.
        if self._config.environment == "development" and self._config.bi_base_url == DEFAULT_BI_BASE_URL:
            raise SesameError(
                "BI/analytics is not available in development environments (back-sqN). "
                "BI queries only work in production for now."
            )
        parsed = query if isinstance(query, BiQuery) else BiQuery.model_validate(query)
        url = f"{self._config.bi_base_url}/analytics/report-query"
        body = _build_body(parsed)
        return with_retry(lambda: self._do_fetch(url, body))

    def _do_fetch(self, url: str, body: dict[str, Any]) -> Any:
        try:
            response = self._client.post(
                url,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self._config.token}",
                    "x-company-id": self._config.company_id,
                    "X-Bi-Version": _BI_VERSION,
                    # The gateway matches X-Region case-sensitively against lowercase
                    # region names; anything else silently falls to the default upstream.
                    "X-Region": self._config.region.lower(),
                    **tenant_headers(self._config),
                },
                json=body,
            )
            if not response.is_success:
                raise SesameApiError(response.status_code, safe_json(response))
            return response.json()
        except SesameApiError:
            raise
        except Exception as exc:
            raise connection_error(exc) from exc


def _unwrap_rows(body: Any) -> list[dict[str, Any]]:
    """Return the rows of a report-query response, whichever contract answered.

    v2 (``X-Bi-Version: 2``, what :class:`BiClient` sends) wraps them in a
    ``{data, meta}`` envelope; v1 answers the bare row list. ``meta`` is dropped:
    every caller pages with its own ``limit``/``offset``. Any other shape raises
    here, naming the shape (never the values), instead of failing later in the
    caller.
    """
    if isinstance(body, list):
        return body
    if isinstance(body, dict) and isinstance(body.get("data"), list):
        return body["data"]
    raise SesameError(
        f"BI report-query returned an unexpected response shape ({_describe_shape(body)}); "
        "expected a row list or a {data: [...]} envelope.",
        response=body,
    )


def _describe_shape(value: Any) -> str:
    """Describe a response body by its keys and types only, safe to log."""
    if value is None:
        return "null"
    if not isinstance(value, dict):
        return type(value).__name__
    keys = [str(key) for key in list(value)[:10]]
    listed = f"object with keys [{', '.join(keys)}]" if keys else "empty object"
    if "data" not in value:
        return listed
    data = value["data"]
    return f"{listed}, data is {'null' if data is None else type(data).__name__}"
