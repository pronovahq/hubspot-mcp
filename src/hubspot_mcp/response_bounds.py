"""Opt-in field projection and local continuation helpers for generic HubSpot reads.

Every helper is a pure no-op when callers omit all bounding parameters, so
default tool calls return HubSpot's response body untouched while callers that
opt into ``fields`` or local slicing (``limit`` / ``max_results`` + ``offset``)
can inspect large payloads in bounded chunks without losing access to any item.
"""
from __future__ import annotations

from typing import Any


def validate_fields(fields: list[str] | None, *, param_name: str = "fields") -> list[str] | None:
    if fields is None:
        return None
    cleaned = [str(f).strip() for f in fields if str(f).strip()]
    if not cleaned:
        raise ValueError(f"{param_name} must be a non-empty list of field names when provided.")
    return cleaned


def validate_paging(
    limit: int | None,
    offset: int = 0,
    *,
    limit_name: str = "limit",
    offset_name: str = "offset",
) -> None:
    if limit is not None and limit < 1:
        raise ValueError(f"{limit_name} must be >= 1.")
    if offset < 0:
        raise ValueError(f"{offset_name} must be >= 0.")


def _extract_path(source: dict[str, Any], parts: list[str]) -> tuple[bool, Any]:
    cur: Any = source
    for part in parts:
        if not isinstance(cur, dict) or part not in cur:
            return False, None
        cur = cur[part]
    return True, cur


def _assign_path(target: dict[str, Any], parts: list[str], value: Any) -> None:
    cur = target
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value


def project_mapping(item: dict[str, Any], fields: list[str]) -> dict[str, Any]:
    """Keep only ``fields`` from ``item``, supporting top-level keys and dot paths."""
    projected: dict[str, Any] = {}
    for field in fields:
        parts = [p for p in field.split(".") if p]
        if not parts:
            continue
        found, value = _extract_path(item, parts)
        if found:
            _assign_path(projected, parts, value)
    return projected


def slice_meta(total: int, offset: int, returned: int, *, total_key: str = "total_in_response") -> dict[str, Any]:
    next_offset = offset + returned
    has_more = next_offset < total
    meta: dict[str, Any] = {
        total_key: total,
        "offset": offset,
        "returned": returned,
        "has_more": has_more,
    }
    if has_more:
        meta["next_offset"] = next_offset
    return meta


def _is_error_payload(body: dict[str, Any]) -> bool:
    return bool(body.get("error")) or (body.get("status") == "error" and "message" in body)


def bound_response(
    body: Any,
    *,
    fields: list[str] | None = None,
    limit: int | None = None,
    offset: int = 0,
    limit_name: str = "limit",
    offset_name: str = "offset",
    paging_key: str = "local_paging",
    total_key: str = "total_in_response",
) -> Any:
    """Apply opt-in field projection and/or local slicing to a HubSpot response body.

    Returns ``body`` unchanged when ``fields`` is ``None``, ``limit`` is ``None``,
    and ``offset`` is ``0``, or when ``body`` is an error payload.
    """
    cleaned_fields = validate_fields(fields)
    validate_paging(limit, offset, limit_name=limit_name, offset_name=offset_name)

    slicing = limit is not None or offset > 0
    if cleaned_fields is None and not slicing:
        return body

    if isinstance(body, dict):
        if _is_error_payload(body):
            return body
        if isinstance(body.get("results"), list):
            items = body["results"]
            total = len(items)
            sliced = items[offset : offset + limit] if limit is not None else items[offset:]
            if cleaned_fields is not None:
                sliced = [project_mapping(x, cleaned_fields) if isinstance(x, dict) else x for x in sliced]
            out = {**body, "results": sliced}
            if slicing:
                out[paging_key] = slice_meta(total, offset, len(sliced), total_key=total_key)
            return out
        if cleaned_fields is not None:
            return project_mapping(body, cleaned_fields)
        return body

    if isinstance(body, list):
        total = len(body)
        sliced = body[offset : offset + limit] if limit is not None else body[offset:]
        if cleaned_fields is not None:
            sliced = [project_mapping(x, cleaned_fields) if isinstance(x, dict) else x for x in sliced]
        if slicing:
            return {"results": sliced, paging_key: slice_meta(total, offset, len(sliced), total_key=total_key)}
        return sliced

    return body
