"""Validación de lanzamiento LTI 1.1 — OAuth 1.0a, HMAC-SHA1.

Tres comprobaciones, todas obligatorias, todas rechazando en caso de fallo:

1. La firma: se recompone sobre los campos del formulario exactos y la URL
   pública del endpoint de lanzamiento, y se compara en tiempo constante.
2. La marca de tiempo: debe estar dentro de LTI_TIMESTAMP_WINDOW_SECONDS de ahora.
3. El nonce: nunca debe haberse visto dentro del TTL del nonce (protección
   contra replay, respaldado por la tabla lti_nonces).

Una herramienta que omita cualquiera de estas aceptará lanzamientos
forjados: cualquiera en la red puede afirmar que es Profesor con tres líneas
de curl. No debilitar este módulo al adaptar la plantilla."""

import base64
import hashlib
import hmac
import time
import urllib.parse

from .. import config, settings_store
from ..db import check_and_store_nonce


def compute_signature(params: dict, http_method: str, base_url: str,
                      consumer_secret: str, token_secret: str = "") -> str:
    """Cadena base de firma OAuth 1.0a + HMAC-SHA1, según RFC 5849 §3.4."""
    filtered = {k: v for k, v in params.items() if k != "oauth_signature"}
    sorted_params = sorted(filtered.items())
    encoded_params = urllib.parse.urlencode(sorted_params, quote_via=urllib.parse.quote)

    base_string = "&".join([
        http_method.upper(),
        urllib.parse.quote(base_url, safe=""),
        urllib.parse.quote(encoded_params, safe=""),
    ])

    signing_key = f"{consumer_secret}&{token_secret}"
    digest = hmac.new(signing_key.encode(), base_string.encode(), hashlib.sha1)
    return base64.b64encode(digest.digest()).decode()


def validate_launch(form: dict, launch_url: str) -> tuple[bool, str]:
    """Validación completa de lanzamiento. Devuelve (ok, razón). La razón es
    segura para registrar pero deliberadamente vaga en las respuestas HTTP."""
    consumer_key = settings_store.get("lti_consumer_key")
    secret = settings_store.get("lti_secret")
    if not consumer_key or not secret:
        return False, "herramienta no configurada (establece credenciales LTI en /admin)"

    if form.get("lti_message_type") != "basic-lti-launch-request":
        return False, "no es una basic-lti-launch-request"
    if form.get("oauth_consumer_key") != consumer_key:
        return False, "oauth_consumer_key desconocido"
    if form.get("oauth_signature_method") != "HMAC-SHA1":
        return False, "método de firma OAuth no soportado"

    try:
        ts = int(form.get("oauth_timestamp", "0"))
    except ValueError:
        return False, "oauth_timestamp mal formado"
    if abs(time.time() - ts) > config.LTI_TIMESTAMP_WINDOW_SECONDS:
        return False, "oauth_timestamp fuera de la ventana permitida"

    nonce = form.get("oauth_nonce", "")
    if not nonce:
        return False, "falta oauth_nonce"

    expected = compute_signature(form, "POST", launch_url, secret)
    received = form.get("oauth_signature", "")
    if not hmac.compare_digest(expected, received):
        return False, "firma no coincide"

    # Solo se consume el nonce después de que la firma verifique, para que un
    # atacante no pueda quemar nonces legítimos con peticiones sin firmar.
    if not check_and_store_nonce(nonce):
        return False, "oauth_nonce reproducido"

    return True, "ok"


def is_instructor(roles_str: str) -> bool:
    """Las cadenas de roles LTI 1.1 varían mucho entre LMS; la coincidencia
    de subcadenas sobre el valor en minúsculas es el estándar pragmático."""
    if not roles_str:
        return False
    roles = roles_str.lower()
    return any(indicator in roles for indicator in (
        "instructor", "teacher", "contentdeveloper",
        "administrator", "teachingassistant",
    ))
