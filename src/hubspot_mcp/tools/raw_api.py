from __future__ import annotations

from typing import Any

from hubspot_mcp.client import HubSpotClient
from hubspot_mcp.errors import HubSpotError, RateLimitError, ScopeError
from hubspot_mcp.response_bounds import bound_response, validate_fields, validate_paging
from hubspot_mcp.tools import tool


def validate_raw_api_read_bounds(
    method: str,
    *,
    fields: list[str] | None = None,
    max_results: int | None = None,
    offset: int = 0,
) -> list[str] | None:
    """Validate opt-in projection/slicing options and restrict them to GET."""
    upper_method = str(method).upper()
    has_read_bounds = fields is not None or max_results is not None or offset != 0
    if upper_method != "GET":
        if has_read_bounds:
            raise ValueError(
                f"fields, max_results, and offset are only supported for GET requests, not {upper_method}."
            )
        return None
    cleaned_fields = validate_fields(fields)
    validate_paging(max_results, offset, limit_name="max_results", offset_name="offset")
    return cleaned_fields


@tool(
    name="hubspot_raw_api",
    description=(
        "Direct HubSpot API call (GET, POST, PATCH, or DELETE) for uncovered endpoints. "
        "Mutating methods (POST, PATCH, DELETE) go through the write-approval gate. "
        "Pass optional fields, max_results, and offset on GET requests to project or locally paginate large responses."
    ),
)
async def hubspot_raw_api(
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    client: HubSpotClient | None = None,
    portal_id: str = "",
    expected_scopes: list[str] | None = None,
    fields: list[str] | None = None,
    max_results: int | None = None,
    offset: int = 0,
) -> dict[str, Any]:
    cleaned_fields = validate_raw_api_read_bounds(
        method,
        fields=fields,
        max_results=max_results,
        offset=offset,
    )
    if client is None:
        return {"error": "HubSpotClient not provided", "tool": "hubspot_raw_api"}
    upper_method = method.upper()
    try:
        if upper_method == "GET":
            resp = await client.get(path, portal_id=portal_id, expected_scopes=expected_scopes)
            return bound_response(
                resp.body,
                fields=cleaned_fields,
                limit=max_results,
                offset=offset,
                limit_name="max_results",
                offset_name="offset",
            )
        if upper_method == "POST":
            resp = await client.post(path, portal_id=portal_id, body=body, expected_scopes=expected_scopes)
            return resp.body
        if upper_method == "PATCH":
            resp = await client.patch(path, portal_id=portal_id, body=body, expected_scopes=expected_scopes)
            return resp.body
        if upper_method == "DELETE":
            resp = await client.delete(path, portal_id=portal_id, expected_scopes=expected_scopes)
            return resp.body
        return {"error": f"Unsupported method: {method}", "tool": "hubspot_raw_api"}
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_raw_api"}
