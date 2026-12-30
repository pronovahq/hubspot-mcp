from __future__ import annotations

from typing import Any
from urllib.parse import quote, urlencode

from hubspot_mcp.client import HubSpotClient
from hubspot_mcp.errors import HubSpotError, RateLimitError, ScopeError
from hubspot_mcp.response_bounds import bound_response, validate_fields, validate_paging
from hubspot_mcp.tools import tool


@tool(
    name="hubspot_list_forms",
    description=(
        "List one page of HubSpot marketing forms from /marketing/v3/forms. "
        "Returns a single upstream page (results and paging.next.after when more pages exist). "
        "Pass limit and after to continue across pages, and optional fields to project each form."
    ),
)
async def hubspot_list_forms(
    client: HubSpotClient,
    portal_id: str,
    limit: int | None = None,
    after: str | None = None,
    fields: list[str] | None = None,
) -> dict[str, Any]:
    cleaned_fields = validate_fields(fields)
    validate_paging(limit, 0)
    params: dict[str, Any] = {}
    if limit is not None:
        params["limit"] = limit
    if after:
        params["after"] = after
    path = "/marketing/v3/forms"
    if params:
        path += "?" + urlencode(params)
    try:
        resp = await client.get(
            path,
            portal_id=portal_id,
            expected_scopes=["forms"],
        )
        return bound_response(resp.body, fields=cleaned_fields)
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_list_forms"}


@tool(name="hubspot_get_form", description="Retrieve a HubSpot marketing form by ID.")
async def hubspot_get_form(
    form_id: str,
    client: HubSpotClient,
    portal_id: str,
) -> dict[str, Any]:
    try:
        resp = await client.get(
            f"/marketing/v3/forms/{quote(form_id, safe='')}",
            portal_id=portal_id,
            expected_scopes=["forms"],
        )
        return resp.body
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_get_form"}


@tool(name="hubspot_create_form", description="Create a new HubSpot marketing form.")
async def hubspot_create_form(
    name: str,
    form_type: str,
    fields: list[dict],
    client: HubSpotClient,
    portal_id: str,
) -> dict[str, Any]:
    try:
        resp = await client.post(
            "/marketing/v3/forms",
            portal_id=portal_id,
            body={"name": name, "formType": form_type, "fields": fields},
            expected_scopes=["forms"],
        )
        return resp.body
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_create_form"}
