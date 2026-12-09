"""Ajustes en tiempo de ejecución, guardados en la base de datos y editados en /admin.

Seis claves, establecidas por el administrador:
  lamb_api_base      — URL base de la instancia LAMB
  lamb_api_key       — clave que esta herramienta usa para llamar a LAMB (solo servidor)
  lti_consumer_key   — debe coincidir con la configuración de Herramienta Externa del LMS
  lti_secret         — secreto compartido, debe coincidir con el LMS
  ia_base_url        — URL base del servicio de IA de la universidad (proxy de análisis)
  ia_api_key         — API key/token del servicio de IA de la universidad
  ia_model           — nombre del modelo de IA a utilizar

Los secretos (lamb_api_key, lti_secret) se guardan tal cual en el archivo
SQLite local — mismo nivel de confianza que un .env. Nunca se envían al
navegador (el formulario de administración muestra solo si están configurados).
"""

import os

from .db import get_conn

RUNTIME_KEYS = ("lamb_api_base", "lamb_api_key", "lti_consumer_key", "lti_secret", "ia_base_url", "ia_api_key", "ia_model")
SECRET_KEYS = ("lamb_api_key", "lti_secret", "ia_api_key")

# Clave de tiempo de ejecución -> variable de entorno usada para pre-sembrar en el primer arranque.
_ENV_SEED = {
    "lamb_api_base": "LAMB_API_BASE",
    "lamb_api_key": "LAMB_API_KEY",
    "lti_consumer_key": "LTI_CONSUMER_KEY",
    "lti_secret": "LTI_SECRET",
    "ia_base_url": "IA_BASE_URL",
    "ia_api_key": "IA_API_KEY",
    "ia_model": "IA_MODEL",
}


def get(key: str) -> str | None:
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def set_value(key: str, value: str) -> None:
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO settings (key, value) VALUES (?, ?)
               ON CONFLICT (key) DO UPDATE SET value = excluded.value""",
            (key, value),
        )


def is_configured() -> bool:
    """True cuando todas las claves de tiempo de ejecución tienen valor — la
    herramienta puede servir lanzamientos y alcanzar LAMB."""
    return all(get(k) for k in RUNTIME_KEYS)


def public_view() -> dict:
    """Lo que el formulario de administración puede ver: valores planos para
    no secretos, y un booleano 'configurado' para secretos (nunca el secreto
    mismo)."""
    view = {}
    for key in RUNTIME_KEYS:
        value = get(key)
        if key in SECRET_KEYS:
            view[key + "_set"] = bool(value)
        else:
            view[key] = value or ""
    return view


def seed_from_env() -> None:
    """Conveniencia de primer arranque: rellena cualquier clave no establecida
    desde su variable de entorno. Nunca sobrescribe un valor ya puesto
    (la página de administración es autoritaria una vez usada)."""
    for key, env_name in _ENV_SEED.items():
        if get(key) is None:
            env_value = os.getenv(env_name, "").strip()
            if env_value:
                set_value(key, env_value)
