from __future__ import annotations

from typing import Any
from urllib.parse import quote

from hubspot_mcp.client import HubSpotClient
from hubspot_mcp.errors import HubSpotError, RateLimitError, ScopeError
from hubspot_mcp.response_bounds import (
    bound_response,
    project_mapping,
    slice_meta,
    validate_fields,
    validate_paging,
)
from hubspot_mcp.tools import tool

_VALID_OBJECT_TYPES = frozenset({"contacts", "companies", "deals", "tickets"})


def _validate_object_type(object_type: str) -> None:
    if object_type not in _VALID_OBJECT_TYPES:
        raise ValueError(f"Invalid object_type '{object_type}'")


@tool(
    name="hubspot_get_property",
    description=(
        "Retrieve a HubSpot property definition (standard or custom) by name. "
        "Pass optional fields to project specific keys from large definitions."
    ),
)
async def hubspot_get_property(
    property_name: str,
    object_type: str,
    client: HubSpotClient,
    portal_id: str,
    fields: list[str] | None = None,
) -> dict[str, Any]:
    _validate_object_type(object_type)
    cleaned_fields = validate_fields(fields)
    try:
        resp = await client.get(
            f"/crm/v3/properties/{object_type}/{quote(property_name, safe='')}",
            portal_id=portal_id,
            expected_scopes=[f"crm.schemas.{object_type}.read"],
        )
        return bound_response(resp.body, fields=cleaned_fields)
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_get_property"}


@tool(
    name="hubspot_list_properties",
    description=(
        "List property definitions for a HubSpot object type from "
        "/crm/v3/properties/{object_type}. Pass optional group_name, name_contains, "
        "fields, limit, and offset to filter, project, or locally paginate large property catalogs."
    ),
)
async def hubspot_list_properties(
    object_type: str,
    client: HubSpotClient,
    portal_id: str,
    fields: list[str] | None = None,
    group_name: str | None = None,
    name_contains: str | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> dict[str, Any]:
    _validate_object_type(object_type)
    cleaned_fields = validate_fields(fields)
    validate_paging(limit, offset)
    try:
        resp = await client.get(
            f"/crm/v3/properties/{object_type}",
            portal_id=portal_id,
            expected_scopes=[f"crm.schemas.{object_type}.read"],
        )
        body = resp.body
        filtering = group_name is not None or name_contains is not None
        slicing = limit is not None or offset > 0
        if cleaned_fields is None and not filtering and not slicing:
            return body
        if not isinstance(body, dict) or not isinstance(body.get("results"), list):
            return bound_response(body, fields=cleaned_fields, limit=limit, offset=offset)

        items = body["results"]
        if group_name is not None:
            items = [item for item in items if isinstance(item, dict) and item.get("groupName") == group_name]
        if name_contains is not None:
            needle = name_contains.lower()
            items = [
                item
                for item in items
                if isinstance(item, dict)
                and (
                    needle in str(item.get("name") or "").lower()
                    or needle in str(item.get("label") or "").lower()
                )
            ]

        total_matched = len(items)
        sliced = items[offset : offset + limit] if limit is not None else items[offset:]
        if cleaned_fields is not None:
            sliced = [project_mapping(item, cleaned_fields) if isinstance(item, dict) else item for item in sliced]
        out = {**body, "results": sliced}
        if filtering or slicing:
            out["local_paging"] = slice_meta(total_matched, offset, len(sliced), total_key="total_matched")
        return out
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_list_properties"}


@tool(name="hubspot_create_property", description="Create a new HubSpot custom property.")
async def hubspot_create_property(
    object_type: str,
    name: str,
    label: str,
    property_type: str,
    field_type: str,
    group_name: str = "contactinformation",
    client: HubSpotClient | None = None,
    portal_id: str = "",
) -> dict[str, Any]:
    if client is None:
        return {"error": "HubSpotClient not provided", "tool": "hubspot_create_property"}
    _validate_object_type(object_type)
    try:
        resp = await client.post(
            f"/crm/v3/properties/{object_type}",
            portal_id=portal_id,
            body={
                "name": name,
                "label": label,
                "type": property_type,
                "fieldType": field_type,
                "groupName": group_name,
            },
            expected_scopes=[f"crm.schemas.{object_type}.write"],
        )
        return resp.body
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_create_property"}


@tool(name="hubspot_update_property", description="Update an existing HubSpot custom property.")
async def hubspot_update_property(
    property_name: str,
    object_type: str,
    updates: dict[str, Any],
    client: HubSpotClient,
    portal_id: str,
) -> dict[str, Any]:
    _validate_object_type(object_type)
    try:
        resp = await client.patch(
            f"/crm/v3/properties/{object_type}/{quote(property_name, safe='')}",
            portal_id=portal_id,
            body=updates,
            expected_scopes=[f"crm.schemas.{object_type}.write"],
        )
        return resp.body
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_update_property"}


@tool(name="hubspot_delete_property", description="Delete a HubSpot custom property.")
async def hubspot_delete_property(
    property_name: str,
    object_type: str,
    client: HubSpotClient,
    portal_id: str,
) -> dict[str, Any]:
    _validate_object_type(object_type)
    try:
        resp = await client.delete(
            f"/crm/v3/properties/{object_type}/{quote(property_name, safe='')}",
            portal_id=portal_id,
            expected_scopes=[f"crm.schemas.{object_type}.write"],
        )
        return resp.body
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_delete_property"}
