"""Model catalog: load from DB and expose for router and forwarder."""

from typing import Any

from app import db


def _load_catalog() -> list[dict[str, Any]]:
    """Return all models from DB (same shape as before: id, api_model_id, cost, size, domain, description, default)."""
    rows = db.list_models()
    return [
        {
            "id": m["id"],
            "api_model_id": m["api_model_id"],
            "cost": m["cost"],
            "size": m["size"],
            "domain": m["domain"],
            "description": m["description"],
            "default": m["default"],
        }
        for m in rows
    ]


def get_catalog_for_router() -> str:
    """Return a text description of the catalog for the router LLM prompt."""
    models = _load_catalog()
    lines = []
    for m in models:
        parts = [
            f"- id: {m.get('id', '')}",
            f"  cost: {m.get('cost', '')}",
            f"  size: {m.get('size', '')}",
            f"  domain: {m.get('domain', '')}",
            f"  description: {m.get('description', '')}",
        ]
        if m.get("default"):
            parts.append("  (default)")
        lines.append("\n".join(parts))
    return "\n\n".join(lines) if lines else "No models in catalog."


def get_model_id_for_api(selected_id: str) -> str | None:
    """Return api_model_id for the given catalog id, or None if not found."""
    m = db.get_model(selected_id)
    return m["api_model_id"] if m else None


def get_model_info(selected_id: str) -> dict[str, Any] | None:
    """Return full model row for forwarder: api_model_id, endpoint (optional)."""
    m = db.get_model(selected_id)
    if not m:
        return None
    return {"api_model_id": m["api_model_id"], "endpoint": m.get("endpoint")}


def get_default_model_id() -> str | None:
    """Return catalog id of the default model (first or marked default)."""
    models = _load_catalog()
    for m in models:
        if m.get("default"):
            return m.get("id")
    return models[0].get("id") if models else None


def is_valid_catalog_id(catalog_id: str) -> bool:
    """Return True if catalog_id exists in the catalog."""
    return get_model_id_for_api(catalog_id) is not None
