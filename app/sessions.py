"""Gestión de sesiones de herramienta y de administración.

Las sesiones de herramienta se emiten tras un lanzamiento LTI válido y se
persisten en SQLite (tabla `sessions`) para que sobrevivan a reinicios. Se
reciben por cookie o por parámetro de consulta `?session=` (fallback seguro
para iframes de LMS).

Las sesiones de administración están separadas (tabla `admin_sessions`).
"""

import secrets
from datetime import datetime, timedelta, timezone

from . import config, db


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_session(user_id: int, resource_link_id: str, consumer_guid: str,
                   is_instructor: bool, hours: int | None = None) -> str:
    """Crea y persiste una sesión de herramienta. Devuelve el token."""
    token = secrets.token_urlsafe(32)
    ttl = hours if hours is not None else config.SESSION_HOURS
    expires = (datetime.now(timezone.utc) + timedelta(hours=ttl)).isoformat(timespec="seconds")
    with db.get_conn() as conn:
        conn.execute(
            """INSERT INTO sessions (token, user_id, resource_link_id, consumer_guid,
                                     is_instructor, created_at, expires_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (token, user_id, resource_link_id, consumer_guid, int(is_instructor),
             now_iso(), expires),
        )
    return token


def get_session(token: str):
    """Devuelve la fila de sesión si existe y no ha expirado, o None."""
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM sessions WHERE token = ?", (token,)
        ).fetchone()
    if row is None:
        return None
    if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
        return None
    return row


def delete_session(token: str) -> None:
    with db.get_conn() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def resolve_session(request) -> dict:
    """Resuelve la sesión de la petición actual (cookie o query param).

    Lanza si no hay sesión válida. Los llamadores deben envolver en try/except
    o usar require_instructor/require_student según proceda.
    """
    token = request.cookies.get("tool_session") or request.query_params.get("session")
    if not token:
        raise ValueError("no session token")
    session = get_session(token)
    if session is None:
        raise ValueError("session not found or expired")
    return session


def require_instructor(request) -> dict:
    session = resolve_session(request)
    if not session["is_instructor"]:
        raise PermissionError("solo el profesorado puede acceder")
    return session


def require_student(request) -> dict:
    session = resolve_session(request)
    if session["is_instructor"]:
        raise PermissionError("el profesorado no puede usar la vista de estudiante")
    return session


# --- Sesiones de administración ----------------------------------------------

def create_admin_session(hours: int | None = None) -> str:
    token = secrets.token_urlsafe(32)
    ttl = hours if hours is not None else config.ADMIN_SESSION_HOURS
    expires = (datetime.now(timezone.utc) + timedelta(hours=ttl)).isoformat(timespec="seconds")
    db.create_admin_session(token, expires)
    return token


def get_admin_session(token: str):
    return db.get_admin_session(token)


def is_admin(request) -> bool:
    token = request.cookies.get("admin_session")
    if not token:
        return False
    row = get_admin_session(token)
    if row is None:
        return False
    if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
        return False
    return True
