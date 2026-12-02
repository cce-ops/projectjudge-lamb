"""Cliente JSON de Gemini con reintentos y cadena de modelos.

Portado de src/lib/ai/gemini.ts, fallback.ts y models.ts:
  - hasta 5 intentos por modelo con backoff 2s,4s,8s,16s
  - timeout 3 min por petición
  - reintenta errores transient (429, 503, UNAVAILABLE, high demand, JSON inválido)
  - al agotar un modelo pasa al siguiente y recuerda cuál funcionó
"""

from __future__ import annotations

import json
import time
import urllib.request
import urllib.error
from typing import Any

AVAILABLE_MODELS = [
    "gemini-flash-latest",
    "gemini-3.8-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
]
DEFAULT_MODEL = "gemini-3.8-flash"
MAX_RETRIES = 4          # 5 intentos
BASE_DELAY_MS = 2000
TIMEOUT_S = 180

_TRANSIENT = ("503", "429", "UNAVAILABLE", "high demand", "timeout", "timed out")


def _is_transient(msg: str) -> bool:
    m = msg.lower()
    return any(t.lower() in m for t in _TRANSIENT)


def generate_json(api_key: str, model: str, prompt: str,
                  schema: dict[str, Any], images: list[dict[str, str]] | None = None,
                  timeout_s: int = TIMEOUT_S) -> dict[str, Any]:
    """Una llamada (sin reintentos) a Gemini generateContent con responseSchema."""
    parts: list[dict[str, Any]] = [{"text": prompt}]
    for img in images or []:
        parts.append({"inlineData": {"data": img["base64"], "mimeType": img.get("mimeType", "image/jpeg")}})

    body = json.dumps({
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": schema,
        },
    }).encode("utf-8")

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        resp = urllib.request.urlopen(req, timeout=timeout_s)
    except urllib.error.HTTPError as e:
        detalle = ""
        try:
            err = json.loads(e.read().decode("utf-8"))
            detalle = err.get("error", {}).get("message", "")
        except Exception:
            pass
        raise RuntimeError(f"HTTP {e.code}: {detalle}" if detalle else f"HTTP {e.code}") from e
    with resp:
        data = json.loads(resp.read().decode("utf-8"))

    text = ""
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError):
        raise RuntimeError("Respuesta vacía")
    if not text:
        raise RuntimeError("Respuesta vacía")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise RuntimeError("UNAVAILABLE: la IA devolvió un JSON inválido")


def generate_json_with_retry(api_key: str, model: str, prompt: str,
                             schema: dict[str, Any],
                             images: list[dict[str, str]] | None = None,
                             on_attempt=None) -> dict[str, Any]:
    """Reintentos dentro de un modelo."""
    last_error = "sin error"
    for intento in range(MAX_RETRIES + 1):
        if on_attempt:
            on_attempt(model, intento + 1, MAX_RETRIES + 1)
        try:
            return generate_json(api_key, model, prompt, schema, images)
        except Exception as e:
            last_error = f"{type(e).__name__}: {e}"
            if not _is_transient(last_error) or intento >= MAX_RETRIES:
                raise
            time.sleep((BASE_DELAY_MS * (2 ** intento)) / 1000.0)
    raise RuntimeError(last_error)


class JsonFallbackClient:
    """Recorre la cadena de modelos empezando por el último que funcionó."""

    def __init__(self, api_key: str, models: list[str] | None = None):
        self.api_key = api_key
        self.models = models or AVAILABLE_MODELS
        if not self.models:
            raise ValueError("La cadena de modelos está vacía")
        self.index = 0
        self.last_model = self.models[0]

    def generate_json(self, prompt: str, schema: dict[str, Any],
                      images: list[dict[str, str]] | None = None,
                      on_attempt=None) -> dict[str, Any]:
        last_error: Exception | None = None
        for offset in range(len(self.models)):
            i = (self.index + offset) % len(self.models)
            model = self.models[i]
            try:
                result = generate_json_with_retry(self.api_key, model, prompt, schema, images, on_attempt)
                self.index = i
                self.last_model = model
                return result
            except Exception as e:
                last_error = e
        raise last_error or RuntimeError("Todos los modelos fallaron.")


def build_chain(selected: str) -> list[str]:
    return [selected] + [m for m in AVAILABLE_MODELS if m != selected]
