"""Explicit MCP safety annotations for every advertised tool across all four surfaces.

Every tool on ``/mcp`` (88), ``/mcp/routed`` (4), ``/mcp/intent`` (13), and
``/mcp/grouped`` (12) carries all four MCP ``ToolAnnotations`` hints explicitly:

* ``read_only_hint`` (``readOnlyHint``): ``True`` only when the tool modifies
  neither HubSpot nor local/server state (drafts, pending previews, snapshots).
* ``destructive_hint`` (``destructiveHint``): ``False`` for reads and purely
  additive writes (creates, list additions, association additions, stored
  previews). ``True`` for tools that delete, archive, merge, remove, deactivate,
  refund/move money, revert, overwrite existing records/files, or multiplex
  mixed/destructive actions.
* ``idempotent_hint`` (``idempotentHint``): ``True`` for reads and for writes
  whose implementation guarantees repeating the same call has no additional
  effect (e.g., ``pronova_apply_changes`` replay guard, ``pronova_undo_changes``,
  ``hubspot_undo_write``, ``hubspot_reject_write``,
  ``hubspot_promote_blueprint_draft``). ``False`` for writes that mint a new
  pending preview/changeset, create duplicate records, mutate based on current
  values (e.g., ``hubspot_parameterize_blueprint_draft``), or lack a replay lock
  on partial failure (including ``hubspot_approve_write``).
* ``open_world_hint`` (``openWorldHint``): ``True`` when the tool may call an
  external service (HubSpot API, HubSpot docs/community web, Vercel AI Gateway /
  Jev router); ``False`` when its interaction is strictly local/closed-world
  (pure math, bundled skills/charters, local rules/blueprints, or the server's
  own pending/audit/trace store).
"""
from __future__ import annotations

from mcp.types import ToolAnnotations


def _ann(
    *,
    read_only: bool,
    destructive: bool,
    idempotent: bool,
    open_world: bool,
) -> ToolAnnotations:
    return ToolAnnotations(
        read_only_hint=read_only,
        destructive_hint=destructive,
        idempotent_hint=idempotent,
        open_world_hint=open_world,
    )


READ_EXTERNAL = _ann(read_only=True, destructive=False, idempotent=True, open_world=True)
READ_LOCAL = _ann(read_only=True, destructive=False, idempotent=True, open_world=False)

WRITE_ADDITIVE_EXTERNAL = _ann(read_only=False, destructive=False, idempotent=False, open_world=True)
WRITE_DESTRUCTIVE_EXTERNAL = _ann(read_only=False, destructive=True, idempotent=False, open_world=True)
WRITE_DESTRUCTIVE_IDEMPOTENT_EXTERNAL = _ann(read_only=False, destructive=True, idempotent=True, open_world=True)

WRITE_LOCAL_DESTRUCTIVE = _ann(read_only=False, destructive=True, idempotent=False, open_world=False)
WRITE_LOCAL_DESTRUCTIVE_IDEMPOTENT = _ann(read_only=False, destructive=True, idempotent=True, open_world=False)


FULL_SURFACE_ANNOTATIONS: dict[str, ToolAnnotations] = {
    # --- External reads (33) ---
    "hubspot_batch_read_deal_splits": READ_EXTERNAL,
    "hubspot_docs_search": READ_EXTERNAL,
    "hubspot_find_duplicates": READ_EXTERNAL,
    "hubspot_find_skills": READ_EXTERNAL,  # routes via external Jev / AI Gateway when enabled
    "hubspot_get_analytics_report": READ_EXTERNAL,
    "hubspot_get_association_schema": READ_EXTERNAL,
    "hubspot_get_engagement": READ_EXTERNAL,
    "hubspot_get_feedback_survey": READ_EXTERNAL,
    "hubspot_get_form": READ_EXTERNAL,
    "hubspot_get_import_status": READ_EXTERNAL,
    "hubspot_get_knowledge_base_article": READ_EXTERNAL,
    "hubspot_get_list": READ_EXTERNAL,
    "hubspot_get_object": READ_EXTERNAL,
    "hubspot_get_payment": READ_EXTERNAL,
    "hubspot_get_pipeline": READ_EXTERNAL,
    "hubspot_get_property": READ_EXTERNAL,
    "hubspot_get_report": READ_EXTERNAL,
    "hubspot_get_ticket_pipeline": READ_EXTERNAL,
    "hubspot_get_user": READ_EXTERNAL,
    "hubspot_get_workflow": READ_EXTERNAL,
    "hubspot_list_associated_records": READ_EXTERNAL,
    "hubspot_list_forms": READ_EXTERNAL,
    "hubspot_list_kb_articles": READ_EXTERNAL,
    "hubspot_list_lists": READ_EXTERNAL,
    "hubspot_list_payments": READ_EXTERNAL,
    "hubspot_list_pipelines": READ_EXTERNAL,
    "hubspot_list_properties": READ_EXTERNAL,
    "hubspot_list_service_automation": READ_EXTERNAL,
    "hubspot_list_users": READ_EXTERNAL,
    "hubspot_list_workflows": READ_EXTERNAL,
    "hubspot_preview_segment": READ_EXTERNAL,
    "hubspot_search_engagements": READ_EXTERNAL,
    "hubspot_search_objects": READ_EXTERNAL,
    # --- Local reads (7) ---
    "hubspot_calculate_metrics": READ_LOCAL,
    "hubspot_list_pending_writes": READ_LOCAL,
    "hubspot_list_recent_audit": READ_LOCAL,
    "hubspot_load_skill": READ_LOCAL,
    "hubspot_pipeline_velocity": READ_LOCAL,
    "hubspot_route": READ_LOCAL,
    "hubspot_status": READ_LOCAL,
    # --- External additive writes / previews (21) ---
    "hubspot_add_to_list": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_associate_records": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_association_schema": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_call": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_dashboard": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_email": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_form": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_list": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_meeting": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_note": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_object": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_pipeline": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_property": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_report": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_task": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_ticket_pipeline": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_user": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_workflow": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_create_workflow_from_blueprint": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_export_data": WRITE_ADDITIVE_EXTERNAL,
    "hubspot_schedule_email": WRITE_ADDITIVE_EXTERNAL,
    # --- External destructive, overwriting, financial, or mixed writes (23) ---
    "hubspot_approve_write": WRITE_DESTRUCTIVE_EXTERNAL,  # executes arbitrary pending write; no in-flight lock
    "hubspot_batch_upsert_deal_splits": WRITE_DESTRUCTIVE_EXTERNAL,
    "hubspot_batch_upsert_objects": WRITE_DESTRUCTIVE_EXTERNAL,
    "hubspot_bulk_update_objects": WRITE_DESTRUCTIVE_EXTERNAL,
    "hubspot_create_refund": WRITE_DESTRUCTIVE_EXTERNAL,  # irreversible financial refund
    "hubspot_deactivate_user": WRITE_DESTRUCTIVE_EXTERNAL,  # DELETE user
    "hubspot_delete_object": WRITE_DESTRUCTIVE_EXTERNAL,  # DELETE record
    "hubspot_delete_property": WRITE_DESTRUCTIVE_EXTERNAL,  # DELETE property
    "hubspot_disassociate_records": WRITE_DESTRUCTIVE_EXTERNAL,  # DELETE association
    "hubspot_enroll_workflow": WRITE_DESTRUCTIVE_EXTERNAL,  # enrolling triggers arbitrary workflow actions
    "hubspot_extract_workflow_blueprint": WRITE_DESTRUCTIVE_EXTERNAL,  # reads HubSpot + overwrites local draft + appends log
    "hubspot_import_data": WRITE_DESTRUCTIVE_EXTERNAL,  # imports/updates CRM data
    "hubspot_merge_objects": WRITE_DESTRUCTIVE_EXTERNAL,  # irreversible merge
    "hubspot_raw_api": WRITE_DESTRUCTIVE_EXTERNAL,  # mixed GET/POST/PATCH/DELETE
    "hubspot_remove_from_list": WRITE_DESTRUCTIVE_EXTERNAL,  # removes memberships
    "hubspot_reorder_stages": WRITE_DESTRUCTIVE_EXTERNAL,  # rewrites stage order
    "hubspot_toggle_workflow": WRITE_DESTRUCTIVE_EXTERNAL,  # enables/disables live automation
    "hubspot_update_list": WRITE_DESTRUCTIVE_EXTERNAL,
    "hubspot_update_object": WRITE_DESTRUCTIVE_EXTERNAL,
    "hubspot_update_pipeline": WRITE_DESTRUCTIVE_EXTERNAL,
    "hubspot_update_property": WRITE_DESTRUCTIVE_EXTERNAL,
    "hubspot_update_user": WRITE_DESTRUCTIVE_EXTERNAL,
    "hubspot_update_workflow": WRITE_DESTRUCTIVE_EXTERNAL,  # PUT removes omitted fields
    # --- External destructive idempotent writes (1) ---
    "hubspot_undo_write": WRITE_DESTRUCTIVE_IDEMPOTENT_EXTERNAL,
    # --- Local state writes (3) ---
    "hubspot_parameterize_blueprint_draft": WRITE_LOCAL_DESTRUCTIVE,  # overwrites draft paths/drops flags; repeat sees placeholder as old_value
    "hubspot_promote_blueprint_draft": WRITE_LOCAL_DESTRUCTIVE_IDEMPOTENT,  # unlinks draft; force=True overwrites
    "hubspot_reject_write": WRITE_LOCAL_DESTRUCTIVE_IDEMPOTENT,  # deletes pending preview from store
}

ROUTED_SURFACE_ANNOTATIONS: dict[str, ToolAnnotations] = {
    "find_capabilities": READ_EXTERNAL,  # routes via external Jev / AI Gateway when enabled
    "call_hubspot": WRITE_DESTRUCTIVE_EXTERNAL,  # mixed proxy to any full-surface tool
    "load_charter": READ_LOCAL,
    "load_skill": READ_LOCAL,
}

INTENT_SURFACE_ANNOTATIONS: dict[str, ToolAnnotations] = {
    # External reads (6)
    "pronova_account_brief": READ_EXTERNAL,
    "pronova_forecast_period": READ_EXTERNAL,
    "pronova_get_deal": READ_EXTERNAL,
    "pronova_records": READ_EXTERNAL,
    "pronova_resolve_record": READ_EXTERNAL,
    "pronova_triage_pipeline": READ_EXTERNAL,
    # Local reads (2)
    "pronova_get_sales_rules": READ_LOCAL,
    "pronova_list_pending_changes": READ_LOCAL,
    # Stored previews that read HubSpot and create a new pending changeset (3)
    "pronova_fix_past_due_close_dates": WRITE_ADDITIVE_EXTERNAL,
    "pronova_log_meeting_outcome": WRITE_ADDITIVE_EXTERNAL,
    "pronova_propose_changes": WRITE_ADDITIVE_EXTERNAL,
    # Replay-guarded external apply and undo (2)
    "pronova_apply_changes": WRITE_DESTRUCTIVE_IDEMPOTENT_EXTERNAL,
    "pronova_undo_changes": WRITE_DESTRUCTIVE_IDEMPOTENT_EXTERNAL,
}

GROUPED_SURFACE_ANNOTATIONS: dict[str, ToolAnnotations] = {
    # External reads (6)
    "companies": READ_EXTERNAL,
    "contacts": READ_EXTERNAL,
    "deals": READ_EXTERNAL,
    "engagements": READ_EXTERNAL,
    "owners": READ_EXTERNAL,
    "pipelines": READ_EXTERNAL,
    # Local reads (1)
    "get_sales_rules": READ_LOCAL,
    # Mixed / overwriting / destructive writes (5)
    "associations": WRITE_DESTRUCTIVE_EXTERNAL,  # mixed read/create/remove (DELETE)
    "manage_contact": WRITE_DESTRUCTIVE_EXTERNAL,  # create/update/batch_update
    "manage_deal": WRITE_DESTRUCTIVE_EXTERNAL,  # create/update/batch_update
    "manage_engagement": WRITE_DESTRUCTIVE_EXTERNAL,  # create/update
    "write_actions": WRITE_DESTRUCTIVE_EXTERNAL,  # mixed list/approve/reject/undo
}

SURFACE_ANNOTATIONS: dict[str, dict[str, ToolAnnotations]] = {
    "full": FULL_SURFACE_ANNOTATIONS,
    "routed": ROUTED_SURFACE_ANNOTATIONS,
    "intent": INTENT_SURFACE_ANNOTATIONS,
    "grouped": GROUPED_SURFACE_ANNOTATIONS,
}


def annotations_for(surface: str, tool_name: str) -> ToolAnnotations:
    """Return the explicit ``ToolAnnotations`` for ``tool_name`` on ``surface``.

    Fails loudly if a newly registered tool lacks an audited entry.
    """
    table = SURFACE_ANNOTATIONS[surface]
    if tool_name not in table:
        raise KeyError(f"Missing explicit ToolAnnotations for {surface}:{tool_name}")
    return table[tool_name]
