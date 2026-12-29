"""Regression tests for MCP audit fixes: wire annotations, descriptions, and opt-in bounded reads."""
from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from intent_fakes import PORTAL, FakeHubSpot
from mcp import Client

from hubspot_mcp.client import HubSpotClient
from hubspot_mcp.config import PortalConfig
from hubspot_mcp.intent import common
from hubspot_mcp.scope_registry import WRITE_TOOLS, get_required_scopes
from hubspot_mcp.tool_annotations import annotations_for
from hubspot_mcp.tools.commerce import hubspot_list_payments
from hubspot_mcp.tools.data import hubspot_import_data
from hubspot_mcp.tools.forms import hubspot_list_forms
from hubspot_mcp.tools.properties import hubspot_get_property, hubspot_list_properties
from hubspot_mcp.tools.raw_api import hubspot_raw_api
from hubspot_mcp.tools.workflows import hubspot_get_workflow, hubspot_list_workflows


def _compact_size(value: Any) -> int:
    return len(json.dumps(value, separators=(",", ":"), ensure_ascii=False))


async def _wire_tools(surface: str) -> dict[str, dict[str, Any]]:
    from hubspot_mcp import server

    async with Client(getattr(server, surface)) as client:
        tools = (await client.list_tools()).tools
    return {
        t.name: t.model_dump(mode="json", by_alias=True, exclude_none=True)
        for t in tools
    }


# ---------------------------------------------------------------------------
# 1. Wire safety annotations across all 117 advertised entries
# ---------------------------------------------------------------------------


async def test_all_117_advertised_tools_publish_explicit_wire_annotations():
    surfaces = {
        "mcp": 88,
        "routed": 4,
        "intent": 13,
        "grouped": 12,
    }
    total = 0
    for surface, expected_count in surfaces.items():
        wire = await _wire_tools(surface)
        assert len(wire) == expected_count, f"{surface}: expected {expected_count} tools, got {len(wire)}"
        total += len(wire)
        for name, payload in wire.items():
            ann = payload.get("annotations")
            assert isinstance(ann, dict), f"{surface}:{name} missing wire annotations"
            for key in ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"):
                assert isinstance(ann.get(key), bool), f"{surface}:{name} missing boolean {key}"
            if ann["readOnlyHint"] is True:
                assert ann["destructiveHint"] is False, f"{surface}:{name} read-only cannot be destructive"
                assert ann["idempotentHint"] is True, f"{surface}:{name} read-only must be idempotent"
    assert total == 117


async def test_full_surface_annotations_match_write_local_destructive_and_external_semantics():
    wire = await _wire_tools("mcp")

    # No mutating domain tool may be labeled read-only.
    for name, payload in wire.items():
        ann = payload["annotations"]
        scopes = get_required_scopes([name])
        is_mutating_scope = any(s.endswith((".write", ".delete")) for s in scopes)
        if name in WRITE_TOOLS or is_mutating_scope:
            assert ann["readOnlyHint"] is False, f"{name} mutates HubSpot but is labeled readOnlyHint=True"

    # Mixed-action and destructive tools.
    for name in (
        "hubspot_raw_api",
        "hubspot_approve_write",
        "hubspot_delete_object",
        "hubspot_delete_property",
        "hubspot_enroll_workflow",
        "hubspot_merge_objects",
        "hubspot_create_refund",
        "hubspot_deactivate_user",
        "hubspot_disassociate_records",
        "hubspot_remove_from_list",
        "hubspot_update_workflow",
        "hubspot_update_object",
        "hubspot_bulk_update_objects",
        "hubspot_batch_upsert_objects",
        "hubspot_batch_upsert_deal_splits",
    ):
        assert wire[name]["annotations"] == {
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": False,
            "openWorldHint": True,
        }, name

    # Local-state blueprint tools reflect actual disk writes and external reads.
    assert wire["hubspot_extract_workflow_blueprint"]["annotations"] == {
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
    assert wire["hubspot_parameterize_blueprint_draft"]["annotations"] == {
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False,
    }
    assert wire["hubspot_promote_blueprint_draft"]["annotations"] == {
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": True,
        "openWorldHint": False,
    }

    # Safety tools: undo (external, idempotent), reject (local, idempotent), pure local reads.
    assert wire["hubspot_undo_write"]["annotations"] == {
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": True,
        "openWorldHint": True,
    }
    assert wire["hubspot_reject_write"]["annotations"] == {
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": True,
        "openWorldHint": False,
    }
    for local_read in (
        "hubspot_calculate_metrics",
        "hubspot_pipeline_velocity",
        "hubspot_list_pending_writes",
        "hubspot_list_recent_audit",
        "hubspot_load_skill",
        "hubspot_route",
        "hubspot_status",
    ):
        assert wire[local_read]["annotations"] == {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        }, local_read

    # Additive external creates stay non-destructive and non-idempotent.
    for create_tool in ("hubspot_create_object", "hubspot_create_note", "hubspot_add_to_list"):
        assert wire[create_tool]["annotations"] == {
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        }, create_tool

    # External reads including Jev-backed skill routing and docs search.
    for ext_read in ("hubspot_get_object", "hubspot_docs_search", "hubspot_find_skills"):
        assert wire[ext_read]["annotations"] == {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": True,
        }, ext_read


async def test_routed_intent_and_grouped_surface_annotations():
    routed_wire = await _wire_tools("routed")
    assert routed_wire["find_capabilities"]["annotations"] == {
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    }
    assert routed_wire["call_hubspot"]["annotations"] == {
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": True,
    }
    for local_routed in ("load_charter", "load_skill"):
        assert routed_wire[local_routed]["annotations"] == {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        }

    intent_wire = await _wire_tools("intent")
    for preview_tool in (
        "pronova_propose_changes",
        "pronova_log_meeting_outcome",
        "pronova_fix_past_due_close_dates",
    ):
        assert intent_wire[preview_tool]["annotations"] == {
            "readOnlyHint": False,
            "destructiveHint": False,
            "idempotentHint": False,
            "openWorldHint": True,
        }, preview_tool
    for apply_or_undo in ("pronova_apply_changes", "pronova_undo_changes"):
        assert intent_wire[apply_or_undo]["annotations"] == {
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": True,
            "openWorldHint": True,
        }, apply_or_undo
    for local_intent in ("pronova_get_sales_rules", "pronova_list_pending_changes"):
        assert intent_wire[local_intent]["annotations"] == {
            "readOnlyHint": True,
            "destructiveHint": False,
            "idempotentHint": True,
            "openWorldHint": False,
        }, local_intent

    grouped_wire = await _wire_tools("grouped")
    assert grouped_wire["get_sales_rules"]["annotations"]["openWorldHint"] is False
    for mixed_or_write in (
        "associations",
        "manage_deal",
        "manage_contact",
        "manage_engagement",
        "write_actions",
    ):
        assert grouped_wire[mixed_or_write]["annotations"] == {
            "readOnlyHint": False,
            "destructiveHint": True,
            "idempotentHint": False,
            "openWorldHint": True,
        }, mixed_or_write


def test_annotations_for_rejects_unlisted_tool():
    with pytest.raises(KeyError, match="Missing explicit ToolAnnotations"):
        annotations_for("full", "hubspot_nonexistent_tool")


# ---------------------------------------------------------------------------
# 2. Accurate descriptions for lists, import, property, raw_api, and status
# ---------------------------------------------------------------------------


async def test_audited_descriptions_reflect_actual_behavior():
    wire = await _wire_tools("mcp")

    for list_tool in ("hubspot_list_workflows", "hubspot_list_forms", "hubspot_list_payments"):
        desc = wire[list_tool]["description"]
        assert "list all" not in desc.lower(), f"{list_tool} still claims 'list all': {desc}"
        assert "one page" in desc.lower() or "single upstream page" in desc.lower()
        assert "limit" in desc and "after" in desc

    import_desc = wire["hubspot_import_data"]["description"]
    assert "fileName" in import_desc or "filename" in import_desc.lower()
    assert "does not read local files" in import_desc.lower()

    prop_desc = wire["hubspot_get_property"]["description"]
    assert "standard or custom" in prop_desc.lower()

    raw_desc = wire["hubspot_raw_api"]["description"]
    for verb in ("GET", "POST", "PATCH", "DELETE"):
        assert verb in raw_desc
    assert "approval" in raw_desc.lower()
    assert "on get requests" in raw_desc.lower()

    status_desc = wire["hubspot_status"]["description"]
    assert "trace log" in status_desc.lower()
    assert "not live model-session cost" in status_desc.lower()


@pytest.mark.asyncio
async def test_hubspot_import_data_preserves_existing_payload_contract(respx_mock):
    client = HubSpotClient(PortalConfig(portal_id="123", token="t"))
    route = respx_mock.post("https://api.hubapi.com/crm/v3/imports").mock(
        return_value=httpx.Response(200, json={"id": "imp-1", "status": "STARTED"})
    )
    result = await hubspot_import_data(
        import_name="Acme import",
        import_file="acme.csv",
        object_type="deals",
        client=client,
        portal_id="123",
    )
    assert result == {"id": "imp-1", "status": "STARTED"}
    assert json.loads(route.calls.last.request.content) == {
        "name": "Acme import",
        "files": [{"fileName": "acme.csv", "fileFormat": "CSV"}],
        "importRequest": {"objectType": "deals"},
    }
    await client.close()


# ---------------------------------------------------------------------------
# 3. Opt-in bounded reads & continuation (raw_api, properties, workflows, forms, payments)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_raw_api_opt_in_fields_and_local_paging_preserve_default_and_full_access(respx_mock):
    client = HubSpotClient(PortalConfig(portal_id="123", token="t"))
    upstream = {
        "results": [
            {
                "id": str(i + 1),
                "createdAt": "2026-01-01T00:00:00Z",
                "properties": {
                    "dealname": f"Acme Corp Deal {i + 1}",
                    "amount": str(1000 * (i + 1)),
                    "description": "X" * 200,
                },
            }
            for i in range(10)
        ],
        "paging": {"next": {"after": "10"}},
    }
    respx_mock.get("https://api.hubapi.com/crm/v3/objects/deals").mock(
        return_value=httpx.Response(200, json=upstream)
    )

    default_res = await hubspot_raw_api(method="GET", path="/crm/v3/objects/deals", client=client, portal_id="123")
    assert default_res == upstream

    collected: list[str] = []
    offset = 0
    page_sizes: list[int] = []
    while True:
        page = await hubspot_raw_api(
            method="GET",
            path="/crm/v3/objects/deals",
            client=client,
            portal_id="123",
            fields=["id", "properties.dealname"],
            max_results=4,
            offset=offset,
        )
        page_sizes.append(_compact_size(page))
        assert page["paging"] == upstream["paging"]
        for row in page["results"]:
            assert set(row) == {"id", "properties"}
            assert set(row["properties"]) == {"dealname"}
            collected.append(row["id"])
        meta = page["local_paging"]
        assert meta["total_in_response"] == 10
        if not meta["has_more"]:
            assert "next_offset" not in meta
            break
        offset = meta["next_offset"]

    assert collected == [str(i + 1) for i in range(10)]
    assert max(page_sizes) < _compact_size(default_res)

    with pytest.raises(ValueError, match="max_results"):
        await hubspot_raw_api(method="GET", path="/crm/v3/objects/deals", client=client, portal_id="123", max_results=0)
    with pytest.raises(ValueError, match="fields"):
        await hubspot_raw_api(method="GET", path="/crm/v3/objects/deals", client=client, portal_id="123", fields=[])
    await client.close()


class _FakeRawClient:
    """In-memory fake HubSpotClient that records every call and returns scripted bodies or errors."""

    def __init__(self, responses: dict[tuple[str, str], Any]) -> None:
        self._responses = responses
        self.calls: list[tuple[str, str, Any]] = []

    async def _dispatch(self, method: str, path: str, body: Any = None) -> Any:
        from hubspot_mcp.client import APIResponse

        self.calls.append((method, path, body))
        outcome = self._responses[(method, path)]
        if isinstance(outcome, Exception):
            raise outcome
        return APIResponse(status_code=200, body=outcome, headers={})

    async def get(self, path: str, portal_id: str, expected_scopes: list[str] | None = None) -> Any:
        return await self._dispatch("GET", path)

    async def post(
        self, path: str, portal_id: str, body: Any = None, expected_scopes: list[str] | None = None
    ) -> Any:
        return await self._dispatch("POST", path, body)

    async def patch(
        self, path: str, portal_id: str, body: Any = None, expected_scopes: list[str] | None = None
    ) -> Any:
        return await self._dispatch("PATCH", path, body)

    async def delete(self, path: str, portal_id: str, expected_scopes: list[str] | None = None) -> Any:
        return await self._dispatch("DELETE", path)

    async def close(self) -> None:
        return None


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["POST", "PATCH", "DELETE", "post"])
@pytest.mark.parametrize(
    "opt_in_kwargs",
    [
        {"fields": ["id"]},
        {"fields": []},
        {"max_results": 5},
        {"max_results": 0},
        {"offset": 1},
        {"offset": -1},
    ],
)
async def test_raw_api_rejects_read_bounds_on_mutations_before_upstream_or_write_gate(
    method: str,
    opt_in_kwargs: dict[str, Any],
    tmp_path,
    monkeypatch,
):
    from hubspot_mcp import config, persistence
    from hubspot_mcp.handlers import HandlerError, handle_tool
    from hubspot_mcp.state import get_store

    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(persistence, "CONFIG_DIR", tmp_path)

    fake_client = _FakeRawClient({})
    with pytest.raises(ValueError, match="only supported for GET"):
        await hubspot_raw_api(
            method=method,
            path="/crm/v3/objects/contacts",
            body={"properties": {"email": "ops@acme.example"}},
            client=fake_client,  # type: ignore[arg-type]
            portal_id="123",
            **opt_in_kwargs,
        )
    assert fake_client.calls == [], "mutation was sent upstream despite rejected read-bounding options"

    portal = PortalConfig(portal_id="123", token="t", scopes_granted=[])
    with pytest.raises(HandlerError, match="only supported for GET"):
        await handle_tool(
            fake_client,
            None,
            portal,
            {
                "tool_name": "hubspot_raw_api",
                "input": {
                    "method": method,
                    "path": "/crm/v3/objects/contacts",
                    "body": {"properties": {"email": "ops@acme.example"}},
                    **opt_in_kwargs,
                },
            },
        )
    assert fake_client.calls == []
    assert await get_store().list_pending("123") == [], "rejected mutation must not stage a pending preview"


@pytest.mark.asyncio
async def test_raw_api_preserves_mutating_envelopes_write_gate_and_error_payloads(tmp_path, monkeypatch):
    from hubspot_mcp import config, persistence
    from hubspot_mcp.errors import HubSpotError
    from hubspot_mcp.handlers import execute_pending_write, handle_tool

    monkeypatch.setattr(config, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(persistence, "CONFIG_DIR", tmp_path)

    batch_envelope = {
        "status": "COMPLETE",
        "results": [{"id": "101", "properties": {"company": "Acme Corp"}}],
        "numErrors": 1,
        "errors": [{"status": "error", "category": "CONFLICT", "message": "Duplicate Acme Corp record"}],
    }
    patch_envelope = {"id": "101", "properties": {"company": "Acme Corp"}, "updatedAt": "2026-10-30T12:00:00Z"}
    delete_envelope: dict[str, Any] = {}
    get_error_envelope = {"status": "error", "message": "Invalid filter", "correlationId": "acme-cid-1"}
    get_partial_envelope = {
        "status": "COMPLETE",
        "results": [
            {"id": "1", "properties": {"dealname": "Acme A", "notes": "secret"}},
            {"id": "2", "properties": {"dealname": "Acme B", "notes": "secret"}},
        ],
        "numErrors": 1,
        "errors": [{"message": "Record 3 not found"}],
    }

    fake_client = _FakeRawClient(
        {
            ("POST", "/crm/v3/objects/contacts/batch/create"): batch_envelope,
            ("PATCH", "/crm/v3/objects/contacts/101"): patch_envelope,
            ("DELETE", "/crm/v3/objects/contacts/101"): delete_envelope,
            ("POST", "/crm/v3/objects/contacts/error"): HubSpotError("HTTP 400 validation failed", status_code=400),
            ("GET", "/crm/v3/objects/deals/error-body"): get_error_envelope,
            ("GET", "/crm/v3/objects/deals/partial"): get_partial_envelope,
            ("GET", "/crm/v3/objects/deals/http-error"): HubSpotError("HTTP 404 not found", status_code=404),
        }
    )

    # Mutating methods preserve raw upstream envelopes verbatim through the write gate.
    portal = PortalConfig(portal_id="123", token="t", scopes_granted=[])
    preview = await handle_tool(
        fake_client,
        None,
        portal,
        {
            "tool_name": "hubspot_raw_api",
            "input": {
                "method": "POST",
                "path": "/crm/v3/objects/contacts/batch/create",
                "body": {"inputs": [{"properties": {"company": "Acme Corp"}}]},
            },
        },
    )
    assert preview["data"]["status"] == "preview"
    assert preview["data"]["approval_tier"] == "FULL_GATE"
    assert fake_client.calls == []

    approved = await execute_pending_write(
        portal, preview["data"]["action_id"], confirm_count=1, client=fake_client  # type: ignore[arg-type]
    )
    assert approved.data["data"] == batch_envelope

    assert (
        await hubspot_raw_api(
            method="PATCH",
            path="/crm/v3/objects/contacts/101",
            body={"properties": {"company": "Acme Corp"}},
            client=fake_client,  # type: ignore[arg-type]
            portal_id="123",
        )
        == patch_envelope
    )
    assert (
        await hubspot_raw_api(
            method="DELETE",
            path="/crm/v3/objects/contacts/101",
            client=fake_client,  # type: ignore[arg-type]
            portal_id="123",
        )
        == delete_envelope
    )
    assert await hubspot_raw_api(
        method="POST",
        path="/crm/v3/objects/contacts/error",
        body={},
        client=fake_client,  # type: ignore[arg-type]
        portal_id="123",
    ) == {"error": "HubSpotError(400): HTTP 400 validation failed", "tool": "hubspot_raw_api"}

    # GET projection/slicing preserves error payloads and top-level error metadata.
    assert (
        await hubspot_raw_api(
            method="GET",
            path="/crm/v3/objects/deals/error-body",
            client=fake_client,  # type: ignore[arg-type]
            portal_id="123",
            fields=["id"],
        )
        == get_error_envelope
    )
    assert await hubspot_raw_api(
        method="GET",
        path="/crm/v3/objects/deals/http-error",
        client=fake_client,  # type: ignore[arg-type]
        portal_id="123",
        fields=["id"],
    ) == {"error": "HubSpotError(404): HTTP 404 not found", "tool": "hubspot_raw_api"}
    partial_res = await hubspot_raw_api(
        method="GET",
        path="/crm/v3/objects/deals/partial",
        client=fake_client,  # type: ignore[arg-type]
        portal_id="123",
        fields=["id", "properties.dealname"],
        max_results=1,
        offset=0,
    )
    assert partial_res["results"] == [{"id": "1", "properties": {"dealname": "Acme A"}}]
    assert partial_res["numErrors"] == 1
    assert partial_res["errors"] == [{"message": "Record 3 not found"}]
    assert partial_res["local_paging"] == {
        "total_in_response": 2,
        "offset": 0,
        "returned": 1,
        "has_more": True,
        "next_offset": 1,
    }


@pytest.mark.asyncio
async def test_properties_opt_in_filter_projection_and_paging(respx_mock):
    client = HubSpotClient(PortalConfig(portal_id="123", token="t"))
    upstream = {
        "results": [
            {
                "name": f"acme_prop_{i:02d}",
                "label": f"Acme Prop {i:02d}",
                "type": "enumeration",
                "fieldType": "select",
                "groupName": "acme_group" if i < 6 else "other_group",
                "description": "Long schema metadata " * 10,
                "options": [{"label": f"Opt {j}", "value": f"opt_{j}"} for j in range(15)],
            }
            for i in range(12)
        ]
    }
    respx_mock.get("https://api.hubapi.com/crm/v3/properties/deals").mock(
        return_value=httpx.Response(200, json=upstream)
    )
    respx_mock.get("https://api.hubapi.com/crm/v3/properties/deals/acme_prop_00").mock(
        return_value=httpx.Response(200, json=upstream["results"][0])
    )

    default_list = await hubspot_list_properties(object_type="deals", client=client, portal_id="123")
    assert default_list == upstream

    page1 = await hubspot_list_properties(
        object_type="deals",
        client=client,
        portal_id="123",
        group_name="acme_group",
        fields=["name", "label", "type"],
        limit=4,
        offset=0,
    )
    page2 = await hubspot_list_properties(
        object_type="deals",
        client=client,
        portal_id="123",
        group_name="acme_group",
        fields=["name", "label", "type"],
        limit=4,
        offset=page1["local_paging"]["next_offset"],
    )
    assert page1["local_paging"] == {"total_matched": 6, "offset": 0, "returned": 4, "has_more": True, "next_offset": 4}
    assert page2["local_paging"] == {"total_matched": 6, "offset": 4, "returned": 2, "has_more": False}
    assert [r["name"] for r in page1["results"] + page2["results"]] == [f"acme_prop_{i:02d}" for i in range(6)]
    assert all(set(r) == {"name", "label", "type"} for r in page1["results"])
    assert _compact_size(page1) < _compact_size(default_list) // 5

    single_default = await hubspot_get_property(property_name="acme_prop_00", object_type="deals", client=client, portal_id="123")
    assert single_default == upstream["results"][0]
    single_proj = await hubspot_get_property(
        property_name="acme_prop_00",
        object_type="deals",
        client=client,
        portal_id="123",
        fields=["name", "label", "type"],
    )
    assert single_proj == {"name": "acme_prop_00", "label": "Acme Prop 00", "type": "enumeration"}
    assert _compact_size(single_proj) < _compact_size(single_default)
    await client.close()


@pytest.mark.asyncio
async def test_workflows_forms_and_payments_opt_in_continuation_and_projection(respx_mock):
    client = HubSpotClient(PortalConfig(portal_id="123", token="t"))

    # Workflow get: default vs actions paging + field projection.
    workflow_body = {
        "id": "wf-1",
        "name": "Acme Renewal Flow",
        "type": "PLATFORM_FLOW",
        "isEnabled": True,
        "revisionId": "7",
        "enrollmentCriteria": {"type": "LIST_BASED", "listFilterBranch": {"filters": [{"value": "x" * 200}]}},
        "actions": [{"actionId": str(i + 1), "type": "SINGLE_CONNECTION", "fields": {"note": "A" * 120}} for i in range(8)],
    }
    respx_mock.get("https://api.hubapi.com/automation/v4/flows/wf-1").mock(
        return_value=httpx.Response(200, json=workflow_body)
    )
    wf_default = await hubspot_get_workflow(workflow_id="wf-1", client=client, portal_id="123")
    assert wf_default == workflow_body

    wf_p1 = await hubspot_get_workflow(
        workflow_id="wf-1",
        client=client,
        portal_id="123",
        fields=["id", "name", "actions"],
        actions_limit=3,
        actions_offset=0,
    )
    assert set(wf_p1) == {"id", "name", "actions", "actions_paging"}
    assert [a["actionId"] for a in wf_p1["actions"]] == ["1", "2", "3"]
    assert wf_p1["actions_paging"] == {"total": 8, "offset": 0, "returned": 3, "has_more": True, "next_offset": 3}
    assert _compact_size(wf_p1) < _compact_size(wf_default)

    # Workflow list: default URL unchanged; opt-in limit/after/fields.
    wf_list_body = {
        "results": [{"id": "wf-1", "name": "Acme Flow", "actions": [{"a": "X" * 100}]}],
        "paging": {"next": {"after": "cursor-2"}},
    }
    wf_list_route = respx_mock.get("https://api.hubapi.com/automation/v4/flows").mock(
        return_value=httpx.Response(200, json=wf_list_body)
    )
    assert await hubspot_list_workflows(client=client, portal_id="123") == wf_list_body
    wf_proj = await hubspot_list_workflows(
        client=client, portal_id="123", limit=10, after="cursor-1", fields=["id", "name"]
    )
    assert [str(c.request.url) for c in wf_list_route.calls] == [
        "https://api.hubapi.com/automation/v4/flows",
        "https://api.hubapi.com/automation/v4/flows?limit=10&after=cursor-1",
    ]
    assert wf_proj == {"results": [{"id": "wf-1", "name": "Acme Flow"}], "paging": {"next": {"after": "cursor-2"}}}

    # Forms list: default URL unchanged; opt-in limit/after/fields.
    form_body = {
        "results": [
            {"id": "f-1", "name": "Acme Form", "formType": "hubspot", "fieldGroups": [{"fields": [{"name": "email"}] * 10}]}
        ],
        "paging": {"next": {"after": "f-2"}},
    }
    forms_route = respx_mock.get("https://api.hubapi.com/marketing/v3/forms").mock(
        return_value=httpx.Response(200, json=form_body)
    )
    assert await hubspot_list_forms(client=client, portal_id="123") == form_body
    forms_proj = await hubspot_list_forms(
        client=client, portal_id="123", limit=25, after="f-0", fields=["id", "name", "formType"]
    )
    assert [str(c.request.url) for c in forms_route.calls] == [
        "https://api.hubapi.com/marketing/v3/forms",
        "https://api.hubapi.com/marketing/v3/forms?limit=25&after=f-0",
    ]
    assert forms_proj == {
        "results": [{"id": "f-1", "name": "Acme Form", "formType": "hubspot"}],
        "paging": {"next": {"after": "f-2"}},
    }
    assert _compact_size(forms_proj) < _compact_size(form_body)

    # Payments list: default URL unchanged; opt-in limit/after/properties.
    pay_body = {
        "results": [{"id": "p-1", "properties": {"hs_amount": "100", "hs_currency": "USD"}}],
        "paging": {"next": {"after": "p-2"}},
    }
    pay_route = respx_mock.get("https://api.hubapi.com/crm/v3/objects/payments").mock(
        return_value=httpx.Response(200, json=pay_body)
    )
    assert await hubspot_list_payments(client=client, portal_id="123") == pay_body
    assert (
        await hubspot_list_payments(
            client=client, portal_id="123", limit=20, after="p-0", properties=["hs_amount", "hs_status"]
        )
        == pay_body
    )
    assert [str(c.request.url) for c in pay_route.calls] == [
        "https://api.hubapi.com/crm/v3/objects/payments",
        "https://api.hubapi.com/crm/v3/objects/payments?limit=20&after=p-0&properties=hs_amount%2Chs_status",
    ]
    await client.close()


# ---------------------------------------------------------------------------
# 4. Detailed forecast opt-in section selection and bounded deal paging
# ---------------------------------------------------------------------------


@pytest.fixture
def forecast_env(monkeypatch, tmp_path):
    from hubspot_mcp import server

    common.clear_caches()

    async def no_sleep(seconds: float) -> None:
        return None

    monkeypatch.setattr(common, "_sleep", no_sleep)
    open_limiter = common.SlidingWindowLimiter(10**9, 1.0)
    monkeypatch.setattr(common, "search_limiter", lambda portal_id: open_limiter)

    rules_dir = tmp_path / "rules"
    rules_dir.mkdir()
    (rules_dir / f"{PORTAL}.yaml").write_text(
        "as_of: 2026-10-30\nhome_currency: EUR\ndefault_owner: rep@example.com\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("HUBSPOT_MCP_RULES_DIR", str(rules_dir))

    http = FakeHubSpot()
    state = {
        "client": http,
        "cache": None,
        "portal_config": PortalConfig(portal_id=PORTAL, token="t", scopes_granted=[]),
        "portal_id": PORTAL,
        "auth_error": None,
    }
    monkeypatch.setattr(server, "_lifespan", lambda ctx: state)
    monkeypatch.setattr(server, "_session_resolver", None)
    yield server, http
    common.clear_caches()


def _seed_forecast_deals(http: FakeHubSpot, count: int) -> None:
    pipelines = {
        "results": [
            {
                "id": "p1",
                "label": "Sales",
                "stages": [
                    {"id": "s2", "label": "Proposal", "displayOrder": 1, "metadata": {"isClosed": "false", "probability": "0.6"}},
                    {"id": "s4", "label": "Closed won", "displayOrder": 2, "metadata": {"isClosed": "true", "probability": "1.0"}},
                ],
            }
        ]
    }
    owners = {"results": [{"id": "11", "email": "rep@example.com", "firstName": "Ada", "lastName": "Rep"}]}
    open_deals = [
        {
            "id": str(1000 + i),
            "properties": {
                "dealname": f"Acme Corp Renewal {i:02d}",
                "dealstage": "s2",
                "pipeline": "p1",
                "hs_is_closed": "false",
                "amount": str(5000 + i * 100),
                "deal_currency_code": "EUR",
                "amount_in_home_currency": str(5000 + i * 100),
                "closedate": "2026-11-20T00:00:00Z",
                "hubspot_owner_id": "11",
                "hs_manual_forecast_category": "COMMIT",
                "notes_last_contacted": "2026-09-25T10:00:00Z",
                "notes_next_activity_date": None,
                "hs_next_step": "Follow up with Acme Corp procurement team on legal redlines",
                "hs_date_entered_current_stage": "2026-10-10T10:00:00Z",
            },
        }
        for i in range(count)
    ]
    http.script("GET", "/crm/v3/pipelines/deals", pipelines)
    http.script("GET", "/crm/v3/owners", owners)
    http.script("POST", "/search", {"results": open_deals, "total": len(open_deals)}, {"results": [], "total": 0})


async def test_forecast_detailed_sections_and_paging_bound_output_and_reach_every_deal(forecast_env):
    server, http = forecast_env
    total_deals = 18

    def _extract(result) -> dict[str, Any]:
        return result.structured_content if result.structured_content is not None else json.loads(result.content[0].text)

    _seed_forecast_deals(http, total_deals)
    async with Client(server.intent) as client:
        full_detailed = _extract(
            await client.call_tool("pronova_forecast_period", {"period": "2026-Q4", "response_format": "detailed"})
        )
    assert len(full_detailed["open_in_period"]) == total_deals
    assert "deal_paging" not in full_detailed

    # Now opt into a single section with bounded paging and walk every deal.
    collected_ids: list[str] = []
    offset = 0
    page_sizes: list[int] = []
    while True:
        common.clear_caches()
        _seed_forecast_deals(http, total_deals)
        async with Client(server.intent) as client:
            page = _extract(
                await client.call_tool(
                    "pronova_forecast_period",
                    {
                        "period": "2026-Q4",
                        "response_format": "detailed",
                        "sections": ["open_in_period"],
                        "deal_limit": 5,
                        "deal_offset": offset,
                    },
                )
            )
        page_sizes.append(_compact_size(page))
        # Summary figures remain identical to the full call, while omitted sections stay absent.
        assert page["figures"] == full_detailed["figures"]
        assert "unsupported_commit" not in page
        assert "closed_won_deals" not in page
        assert "movers" not in page
        collected_ids.extend(d["id"] for d in page["open_in_period"])
        paging = page["deal_paging"]["open_in_period"]
        assert paging["total"] == total_deals
        if not paging["has_more"]:
            assert "next_offset" not in paging
            break
        offset = paging["next_offset"]

    assert collected_ids == [d["id"] for d in full_detailed["open_in_period"]]
    assert max(page_sizes) < _compact_size(full_detailed) // 2


def _seed_forecast_with_excluded_deals(
    http: FakeHubSpot,
    *,
    home_count: int,
    excluded_open_count: int,
    excluded_won_count: int,
) -> None:
    pipelines = {
        "results": [
            {
                "id": "p1",
                "label": "Sales",
                "stages": [
                    {"id": "s2", "label": "Proposal", "displayOrder": 1, "metadata": {"isClosed": "false", "probability": "0.6"}},
                    {"id": "s4", "label": "Closed won", "displayOrder": 2, "metadata": {"isClosed": "true", "probability": "1.0"}},
                ],
            }
        ]
    }
    owners = {"results": [{"id": "11", "email": "rep@example.com", "firstName": "Ada", "lastName": "Rep"}]}
    open_deals = [
        {
            "id": str(1000 + i),
            "properties": {
                "dealname": f"Acme Corp EUR Renewal {i:03d}",
                "dealstage": "s2",
                "pipeline": "p1",
                "hs_is_closed": "false",
                "amount": str(5000 + i * 100),
                "deal_currency_code": "EUR",
                "amount_in_home_currency": str(5000 + i * 100),
                "closedate": "2026-11-20T00:00:00Z",
                "hubspot_owner_id": "11",
                "hs_manual_forecast_category": "COMMIT",
                "notes_last_contacted": "2026-10-25T10:00:00Z",
                "notes_next_activity_date": "2026-11-05T10:00:00Z",
                "hs_next_step": "Acme Corp procurement review",
                "hs_date_entered_current_stage": "2026-10-20T10:00:00Z",
            },
        }
        for i in range(home_count)
    ]
    open_deals.extend(
        {
            "id": str(3000 + i),
            "properties": {
                "dealname": f"Acme Corp Foreign Open {i:03d}",
                "dealstage": "s2",
                "pipeline": "p1",
                "hs_is_closed": "false",
                "amount": str(2500 + i * 10),
                "deal_currency_code": "USD" if i % 2 == 0 else "GBP",
                "amount_in_home_currency": None,
                "closedate": "2026-11-25T00:00:00Z",
                "hubspot_owner_id": "11",
                "hs_manual_forecast_category": "PIPELINE",
                "notes_last_contacted": "2026-10-25T10:00:00Z",
                "notes_next_activity_date": "2026-11-05T10:00:00Z",
                "hs_next_step": "Confirm Acme Corp currency mapping",
                "hs_date_entered_current_stage": "2026-10-20T10:00:00Z",
            },
        }
        for i in range(excluded_open_count)
    )
    won_deals = [
        {
            "id": str(5000 + i),
            "properties": {
                "dealname": f"Acme Corp Foreign Won {i:03d}",
                "dealstage": "s4",
                "pipeline": "p1",
                "hs_is_closed": "true",
                "hs_is_closed_won": "true",
                "amount": str(4000 + i * 10),
                "deal_currency_code": "USD",
                "amount_in_home_currency": None,
                "closedate": "2026-10-15T00:00:00Z",
                "hubspot_owner_id": "11",
            },
        }
        for i in range(excluded_won_count)
    ]
    http.script("GET", "/crm/v3/pipelines/deals", pipelines)
    http.script("GET", "/crm/v3/owners", owners)
    http.script("POST", "/search", {"results": open_deals, "total": len(open_deals)}, {"results": won_deals, "total": len(won_deals)})


async def test_forecast_excluded_diagnostics_stress_bounded_and_retrievable(forecast_env):
    from hubspot_mcp.intent import forecast as forecast_mod
    from hubspot_mcp.intent.rules import SalesRules

    server, http = forecast_env
    excluded_open_count = 95
    excluded_won_count = 25
    total_excluded = excluded_open_count + excluded_won_count

    def _extract(result) -> dict[str, Any]:
        return result.structured_content if result.structured_content is not None else json.loads(result.content[0].text)

    # 1. Default calls preserve all excluded rows and one warning per excluded deal.
    _seed_forecast_with_excluded_deals(
        http, home_count=4, excluded_open_count=excluded_open_count, excluded_won_count=excluded_won_count
    )
    async with Client(server.intent) as client:
        default_concise = _extract(await client.call_tool("pronova_forecast_period", {"period": "2026-Q4"}))
    assert len(default_concise["excluded"]) == total_excluded
    assert len(default_concise["warnings"]) == total_excluded
    assert "deal_paging" not in default_concise

    common.clear_caches()
    _seed_forecast_with_excluded_deals(
        http, home_count=4, excluded_open_count=excluded_open_count, excluded_won_count=excluded_won_count
    )
    async with Client(server.intent) as client:
        default_detailed = _extract(
            await client.call_tool("pronova_forecast_period", {"period": "2026-Q4", "response_format": "detailed"})
        )
    assert default_detailed["excluded"] == default_concise["excluded"]
    assert default_detailed["warnings"] == default_concise["warnings"]
    assert "deal_paging" not in default_detailed

    # 2. Explicit paging bounds excluded rows AND collapses per-deal warnings to one truthful summary warning.
    collected_concise: list[dict[str, Any]] = []
    collected_detailed: list[dict[str, Any]] = []
    page_sizes: list[int] = []
    offset = 0
    while True:
        common.clear_caches()
        _seed_forecast_with_excluded_deals(
            http, home_count=4, excluded_open_count=excluded_open_count, excluded_won_count=excluded_won_count
        )
        async with Client(server.intent) as client:
            page_concise = _extract(
                await client.call_tool(
                    "pronova_forecast_period",
                    {
                        "period": "2026-Q4",
                        "response_format": "concise",
                        "sections": ["excluded"],
                        "deal_limit": 20,
                        "deal_offset": offset,
                    },
                )
            )

        common.clear_caches()
        _seed_forecast_with_excluded_deals(
            http, home_count=4, excluded_open_count=excluded_open_count, excluded_won_count=excluded_won_count
        )
        async with Client(server.intent) as client:
            page_detailed = _extract(
                await client.call_tool(
                    "pronova_forecast_period",
                    {
                        "period": "2026-Q4",
                        "response_format": "detailed",
                        "sections": ["excluded"],
                        "deal_limit": 20,
                        "deal_offset": offset,
                    },
                )
            )

        # Stable retrieval independent of response_format.
        assert page_concise == page_detailed
        page_sizes.append(_compact_size(page_concise))

        assert page_concise["figures"] == default_concise["figures"]
        assert page_concise["by_currency"] == default_concise["by_currency"]
        assert page_concise["counts"] == default_concise["counts"]
        assert len(page_concise["excluded"]) <= 20
        assert len(page_concise["warnings"]) == 1
        assert str(total_excluded) in page_concise["warnings"][0]
        assert "GBP" in page_concise["warnings"][0] and "USD" in page_concise["warnings"][0]
        assert "no exchange rate is assumed" in page_concise["warnings"][0]

        meta = page_concise["deal_paging"]["excluded"]
        assert meta["total"] == total_excluded
        assert meta["offset"] == offset
        assert meta["returned"] == len(page_concise["excluded"])
        collected_concise.extend(page_concise["excluded"])
        collected_detailed.extend(page_detailed["excluded"])
        if not meta["has_more"]:
            assert "next_offset" not in meta
            break
        offset = meta["next_offset"]

    assert collected_concise == default_concise["excluded"]
    assert collected_detailed == default_detailed["excluded"]
    assert max(page_sizes) < _compact_size(default_concise) // 4

    # 3. Non-excluded warnings (e.g. search truncation) remain intact alongside the excluded summary warning.
    rules = SalesRules(as_of="2026-10-30", home_currency="EUR")
    synthetic_deals = [
        {
            "id": str(7000 + i),
            "properties": {
                "dealname": f"Acme Corp USD {i}",
                "dealstage": "s2",
                "hs_is_closed": "false",
                "amount": "1000",
                "deal_currency_code": "USD",
                "amount_in_home_currency": None,
                "closedate": "2026-11-20T00:00:00Z",
                "hs_manual_forecast_category": "PIPELINE",
            },
        }
        for i in range(40)
    ]
    fc = forecast_mod.compute_forecast(synthetic_deals, rules, period="2026-Q4")
    dctx = common.DealContext(
        portal_id=PORTAL,
        region="na1",
        rules=rules,
        pipelines=common.PipelineIndex(),
        owners=common.OwnerIndex({}),
    )
    paged_truncated = forecast_mod.render_forecast(
        fc,
        dctx,
        owner=None,
        response_format="concise",
        truncated=True,
        sections=["open_in_period"],
        deal_limit=5,
        deal_offset=0,
    )
    assert len(paged_truncated["excluded"]) == 5
    assert paged_truncated["deal_paging"]["excluded"] == {
        "total": 40,
        "offset": 0,
        "returned": 5,
        "has_more": True,
        "next_offset": 5,
    }
    assert len(paged_truncated["warnings"]) == 2
    assert "40 deals (USD)" in paged_truncated["warnings"][0]
    assert "10,000-result cap" in paged_truncated["warnings"][1]
