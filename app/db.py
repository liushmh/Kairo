"""Local SQLite DB for model catalog: init, seed from YAML, CRUD."""

from pathlib import Path
from typing import Any

import yaml

from app.config import get_settings

def _db_path() -> Path:
    root = Path(__file__).resolve().parent.parent
    return root / "data" / "models.db"


def _yaml_path() -> Path:
    return Path(__file__).resolve().parent.parent / "config" / "models.yaml"


def get_connection():
    """Return a DB connection (caller must close or use as context manager)."""
    import sqlite3
    path = get_settings().db_path
    if not path:
        path = str(_db_path())
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(path)


def init_db() -> None:
    """Create models table if not exists; seed from YAML if empty."""
    conn = get_connection()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS models (
                id TEXT PRIMARY KEY,
                api_model_id TEXT NOT NULL,
                cost TEXT,
                size TEXT,
                domain TEXT,
                description TEXT,
                endpoint TEXT,
                is_default INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
        """)
        conn.commit()
        cursor = conn.execute("SELECT COUNT(*) FROM models")
        if cursor.fetchone()[0] == 0:
            _seed_from_yaml(conn)
    finally:
        conn.close()


def _seed_from_yaml(conn) -> None:
    """Load config/models.yaml and insert into DB."""
    from datetime import datetime
    path = _yaml_path()
    if not path.exists():
        return
    with path.open() as f:
        data = yaml.safe_load(f)
    models = (data or {}).get("models", [])
    now = datetime.utcnow().isoformat() + "Z"
    for m in models:
        conn.execute(
            """INSERT OR REPLACE INTO models
               (id, api_model_id, cost, size, domain, description, endpoint, is_default, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                m.get("id", ""),
                m.get("api_model_id", ""),
                m.get("cost", ""),
                m.get("size", ""),
                m.get("domain", ""),
                m.get("description", ""),
                m.get("endpoint") or None,
                1 if m.get("default") else 0,
                now,
            ),
        )
    conn.commit()


def _row_to_model(row: tuple) -> dict[str, Any]:
    """Convert DB row to catalog model dict."""
    return {
        "id": row[0],
        "api_model_id": row[1],
        "cost": row[2],
        "size": row[3],
        "domain": row[4],
        "description": row[5],
        "endpoint": row[6],
        "default": bool(row[7]),
        "created_at": row[8],
    }


def list_models() -> list[dict[str, Any]]:
    """Return all models from DB."""
    conn = get_connection()
    try:
        cursor = conn.execute(
            "SELECT id, api_model_id, cost, size, domain, description, endpoint, is_default, created_at FROM models ORDER BY is_default DESC, id"
        )
        return [_row_to_model(r) for r in cursor.fetchall()]
    finally:
        conn.close()


def get_model(catalog_id: str) -> dict[str, Any] | None:
    """Return one model by id or None."""
    conn = get_connection()
    try:
        cursor = conn.execute(
            "SELECT id, api_model_id, cost, size, domain, description, endpoint, is_default, created_at FROM models WHERE id = ?",
            (catalog_id,),
        )
        row = cursor.fetchone()
        return _row_to_model(row) if row else None
    finally:
        conn.close()


def add_model(
    id: str,
    api_model_id: str,
    *,
    cost: str = "",
    size: str = "",
    domain: str = "",
    description: str = "",
    endpoint: str | None = None,
    is_default: bool = False,
) -> dict[str, Any]:
    """Insert a model; if is_default, unset other defaults. Returns added model."""
    from datetime import datetime
    conn = get_connection()
    try:
        if is_default:
            conn.execute("UPDATE models SET is_default = 0")
        now = datetime.utcnow().isoformat() + "Z"
        conn.execute(
            """INSERT INTO models (id, api_model_id, cost, size, domain, description, endpoint, is_default, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (id, api_model_id, cost, size, domain, description, endpoint, 1 if is_default else 0, now),
        )
        conn.commit()
        return get_model(id) or {}
    finally:
        conn.close()


def remove_model(catalog_id: str) -> bool:
    """Delete model by id. Returns True if deleted."""
    conn = get_connection()
    try:
        cursor = conn.execute("DELETE FROM models WHERE id = ?", (catalog_id,))
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()


def update_model(
    catalog_id: str,
    *,
    api_model_id: str | None = None,
    cost: str | None = None,
    size: str | None = None,
    domain: str | None = None,
    description: str | None = None,
    endpoint: str | None = None,
    is_default: bool | None = None,
) -> dict[str, Any] | None:
    """Update model by id. Returns updated model or None if not found."""
    from datetime import datetime
    m = get_model(catalog_id)
    if not m:
        return None
    conn = get_connection()
    try:
        if is_default:
            conn.execute("UPDATE models SET is_default = 0")
        updates = []
        params = []
        if api_model_id is not None:
            updates.append("api_model_id = ?")
            params.append(api_model_id)
        if cost is not None:
            updates.append("cost = ?")
            params.append(cost)
        if size is not None:
            updates.append("size = ?")
            params.append(size)
        if domain is not None:
            updates.append("domain = ?")
            params.append(domain)
        if description is not None:
            updates.append("description = ?")
            params.append(description)
        if endpoint is not None:
            updates.append("endpoint = ?")
            params.append(endpoint if endpoint else None)
        if is_default is not None:
            updates.append("is_default = ?")
            params.append(1 if is_default else 0)
        if not updates:
            return m
        params.append(catalog_id)
        conn.execute(f"UPDATE models SET {', '.join(updates)} WHERE id = ?", params)
        conn.commit()
        return get_model(catalog_id)
    finally:
        conn.close()
