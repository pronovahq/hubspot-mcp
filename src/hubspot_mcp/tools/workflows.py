from __future__ import annotations

from typing import Any
from urllib.parse import quote, urlencode

from hubspot_mcp.blueprints.workflows import get_blueprint, list_blueprints, reload_blueprints
from hubspot_mcp.blueprints.workflows.converter import blueprint_to_v4_payload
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


@tool(
    name="hubspot_get_workflow",
    description=(
        "Retrieve a HubSpot workflow by ID. Pass optional fields or "
        "actions_limit/actions_offset to bound large workflow responses while "
        "preserving continuation over actions."
    ),
)
async def hubspot_get_workflow(
    workflow_id: str,
    client: HubSpotClient,
    portal_id: str,
    fields: list[str] | None = None,
    actions_limit: int | None = None,
    actions_offset: int = 0,
) -> dict[str, Any]:
    cleaned_fields = validate_fields(fields)
    validate_paging(
        actions_limit,
        actions_offset,
        limit_name="actions_limit",
        offset_name="actions_offset",
    )
    try:
        resp = await client.get(
            f"/automation/v4/flows/{quote(workflow_id, safe='')}",
            portal_id=portal_id,
            expected_scopes=["automation"],
        )
        body = resp.body
        slicing_actions = actions_limit is not None or actions_offset > 0
        if cleaned_fields is None and not slicing_actions:
            return body
        if not isinstance(body, dict):
            return body

        out = dict(body)
        actions_paging: dict[str, Any] | None = None
        if slicing_actions and isinstance(out.get("actions"), list):
            actions = out["actions"]
            sliced = (
                actions[actions_offset : actions_offset + actions_limit]
                if actions_limit is not None
                else actions[actions_offset:]
            )
            out["actions"] = sliced
            actions_paging = slice_meta(len(actions), actions_offset, len(sliced), total_key="total")
            out["actions_paging"] = actions_paging

        if cleaned_fields is not None:
            out = project_mapping(out, cleaned_fields)
            if actions_paging is not None:
                out["actions_paging"] = actions_paging
        return out
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_get_workflow"}


@tool(
    name="hubspot_list_workflows",
    description=(
        "List one page of HubSpot workflows from /automation/v4/flows. Returns a "
        "single upstream page (results and paging.next.after when more pages exist). "
        "Pass limit and after to continue across pages, and optional fields to project each workflow."
    ),
)
async def hubspot_list_workflows(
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
    path = "/automation/v4/flows"
    if params:
        path += "?" + urlencode(params)
    try:
        resp = await client.get(
            path,
            portal_id=portal_id,
            expected_scopes=["automation"],
        )
        return bound_response(resp.body, fields=cleaned_fields)
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_list_workflows"}


@tool(name="hubspot_create_workflow", description="Create a new HubSpot workflow.")
async def hubspot_create_workflow(
    name: str,
    object_type: str,
    enrollment: dict[str, Any],
    actions: list[dict[str, Any]],
    client: HubSpotClient,
    portal_id: str,
) -> dict[str, Any]:
    """Create a workflow via the V4 Flows API.

    ``object_type`` (e.g. "Contact-based", "Deal-based") resolves both the V4
    ``objectTypeId`` and ``type``. ``enrollment`` and ``actions`` use the
    blueprint-spec shape consumed by ``blueprint_to_v4_payload``; see the
    blueprint modules for examples.
    """
    spec = {
        "name": name,
        "object_type": object_type,
        "enrollment": enrollment,
        "actions": actions,
    }
    try:
        payload = blueprint_to_v4_payload(spec)
        resp = await client.post(
            "/automation/v4/flows",
            portal_id=portal_id,
            body=payload,
            expected_scopes=["automation"],
        )
        return resp.body
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_create_workflow"}
    except ValueError as exc:
        return {
            "error": str(exc),
            "tool": "hubspot_create_workflow",
            "hint": (
                "Use the blueprint-spec shape for enrollment/actions, or use "
                "hubspot_create_workflow_from_blueprint for a template."
            ),
        }


# Server-managed fields the V4 docs say to remove from a GET response before
# re-PUTting it as an update; keeping them causes validation errors.
_PUT_STRIP_FIELDS = ("createdAt", "updatedAt", "dataSources", "id")


def _strip_for_put(body: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in body.items() if k not in _PUT_STRIP_FIELDS}


@tool(name="hubspot_update_workflow", description="Update an existing HubSpot workflow.")
async def hubspot_update_workflow(
    workflow_id: str,
    revision_id: str,
    body: dict[str, Any],
    client: HubSpotClient,
    portal_id: str,
) -> dict[str, Any]:
    """Update a workflow via the V4 Flows API (PUT).

    V4 requires PUT with the workflow's current ``revisionId`` in the body, and
    any field omitted from the body is deleted from the workflow. ``body`` must
    therefore be a *full* workflow payload — typically a prior GET response,
    optionally with caller edits merged in. GET the workflow first to obtain
    ``revision_id`` and the current body.
    """
    try:
        resp = await client.put(
            f"/automation/v4/flows/{quote(workflow_id, safe='')}",
            portal_id=portal_id,
            body={**_strip_for_put(body), "revisionId": revision_id},
            expected_scopes=["automation"],
        )
        return resp.body
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_update_workflow"}


@tool(name="hubspot_enroll_workflow", description="Enroll records into a HubSpot workflow.")
async def hubspot_enroll_workflow(
    workflow_id: str,
    object_ids: list[str],
    client: HubSpotClient,
    portal_id: str,
) -> dict[str, Any]:
    try:
        resp = await client.post(
            f"/automation/v4/flows/{quote(workflow_id, safe='')}/enrollments",
            portal_id=portal_id,
            body={"objectIds": object_ids},
            expected_scopes=["automation"],
        )
        return resp.body
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_enroll_workflow"}


@tool(name="hubspot_toggle_workflow", description="Toggle a HubSpot workflow on or off.")
async def hubspot_toggle_workflow(
    workflow_id: str,
    enabled: bool,
    client: HubSpotClient,
    portal_id: str,
) -> dict[str, Any]:
    try:
        resp = await client.post(
            f"/automation/v4/flows/{quote(workflow_id, safe='')}/toggle",
            portal_id=portal_id,
            body={"enabled": enabled},
            expected_scopes=["automation"],
        )
        return resp.body
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_toggle_workflow"}


@tool(
    name="hubspot_create_workflow_from_blueprint",
    description="Create a new HubSpot workflow from a blueprint (shipped template or one extracted from another portal).",
)
async def hubspot_create_workflow_from_blueprint(
    blueprint_name: str,
    client: HubSpotClient,
    portal_id: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        # Fresh processes load only packaged blueprints at import (by design, for
        # test isolation). Reload from disk so a user-promoted blueprint is visible
        # to this create call in any process — daemon, in-process CLI, or fresh run.
        reload_blueprints()
        blueprint = get_blueprint(blueprint_name)
        if blueprint is None:
            available = [b.name for b in list_blueprints()]
            return {
                "error": f"Blueprint '{blueprint_name}' not found.",
                "available_blueprints": available,
            }

        merged_params = dict(params or {})
        # Merge parameter defaults from blueprint schema
        for key, info in blueprint.parameter_schema.items():
            if key not in merged_params:
                default = info.get("default")
                if default is not None:
                    merged_params[key] = default

        if blueprint.build is None:
            return {
                "error": "Blueprint build function is missing.",
                "tool": "hubspot_create_workflow_from_blueprint",
            }
        spec = blueprint.build(merged_params)
        if not spec.get("name"):
            spec["name"] = merged_params.get("name") or blueprint_name

        payload = blueprint_to_v4_payload(spec)

        resp = await client.post(
            "/automation/v4/flows",
            portal_id=portal_id,
            body=payload,
            expected_scopes=["automation"],
        )
        return resp.body
    except (HubSpotError, RateLimitError, ScopeError) as exc:
        return {"error": str(exc), "tool": "hubspot_create_workflow_from_blueprint"}
    except ValueError as exc:
        return {
            "error": str(exc),
            "tool": "hubspot_create_workflow_from_blueprint",
            "hint": (
                "Some blueprints cannot be auto-created due to unsupported V4 API features: "
                "property-relative task due dates (e.g. '{{deadline - 5d}}'), "
                "unknown custom-object event triggers, placeholder team IDs, missing marketing email content_id, "
                "or missing custom properties/deal stages in the target portal. "
                "For a workflow that already exists in a portal, extract it with "
                "hubspot_extract_workflow_blueprint, parameterize the draft, then promote and "
                "create from it; build the rest manually in the HubSpot UI."
            ),
        }
