"""Configuración de arranque (boot config) de herramientas-ingenieria-lamb.

Dos niveles:
  - CONFIG DE ARRANQUE (aquí, desde entorno): valores necesarios antes de que
    la app pueda servir nada, o que describen la topología del despliegue:
    credenciales de admin, URL pública, ruta de la base de datos. Valores
    obligatorios faltantes detienen la app al importar.
  - CONFIG EN TIEMPO DE EJECUCIÓN (app/settings_store.py, en BD): URL y key de
    LAMB, consumer key y secret de LTI, establecidos por el admin a través de
    /admin. Estos pueden cambiar sin redeploy y NO son requeridos al arrancar:
    una herramienta sin configurar simplemente rechaza lanzamientos hasta que
    el admin los rellene.

Por conveniencia (docker, CI, tests) los valores de tiempo de ejecución PUEDEN
pre-semblarse desde el entorno en el primer arranque —ver settings_store.py.
Una vez establecidos por la página de administración, el valor almacenado gana
sobre el entorno.
"""

import os


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(
            f"Falta la variable de entorno obligatoria {name} — copia .env.example a .env y rellénala."
        )
    return value


# --- Config de arranque (obligatoria) ----------------------------------------
ADMIN_USERNAME = _required("ADMIN_USERNAME")
ADMIN_PASSWORD = _required("ADMIN_PASSWORD")
# URL pública de esta herramienta tal como la ve el LMS. Requerido detrás de un
# proxy inverso: la firma OAuth se calcula sobre la URL que el LMS usó, y la
# página de administración muestra "{PUBLIC_BASE_URL}/lti/launch" como la URL
# de la herramienta a registrar.
PUBLIC_BASE_URL = _required("PUBLIC_BASE_URL").rstrip("/")

# --- Config de arranque (opcional) -------------------------------------------
TOOL_DB_PATH = os.getenv("TOOL_DB_PATH", "data/tool.db")
SESSION_HOURS = int(os.getenv("SESSION_HOURS", "8"))
ADMIN_SESSION_HOURS = int(os.getenv("ADMIN_SESSION_HOURS", "12"))

# Protección contra replay OAuth 1.0: cuánto puede desviarse la marca de
# tiempo de un lanzamiento, y cuánto recordamos los nonces (debe ser >= ventana).
LTI_TIMESTAMP_WINDOW_SECONDS = 300
LTI_NONCE_TTL_SECONDS = 900

# Endpoint de lanzamiento LTI que el admin registra en el LMS.
LTI_LAUNCH_URL = f"{PUBLIC_BASE_URL}/lti/launch"
