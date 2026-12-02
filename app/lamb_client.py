"""Cliente para la API compatible con OpenAI de LAMB.

Dos llamadas son todo lo que necesita esta herramienta:
  - list_models(): rellena el selector de asistente del profesorado.
  - stream_chat(): reenvía una completación en streaming al navegador del estudiante.

La clave de LAMB vive aquí, solo en el servidor, y NUNCA llega al navegador.
Los asistentes se dirigen por su id de modelo, que LAMB da con la forma
"lamb_assistant.<id>".
"""

import json
from typing import Iterator

import httpx

from . import settings_store


class NotConfigured(RuntimeError):
    """Se lanza cuando el administrador aún no ha configurado la URL y clave de LAMB."""


def _lamb():
    base = settings_store.get("lamb_api_base")
    key = settings_store.get("lamb_api_key")
    if not base or not key:
        raise NotConfigured("La URL y la clave de LAMB no están configuradas — configura la herramienta en /admin.")
    return base.rstrip("/"), {"Authorization": f"Bearer {key}"}


def list_models() -> list[dict]:
    """Devuelve [{id, name}] para los asistentes que esta clave puede ver."""
    base, headers = _lamb()
    url = f"{base}/v1/models"
    resp = httpx.get(url, headers=headers, timeout=30)
    resp.raise_for_status()
    data = resp.json().get("data", [])
    models = []
    for m in data:
        mid = m.get("id", "")
        # LAMB expone sin nombre de muestra en /v1_models — se deriva uno del id
        # quitando el prefijo "lamb_assistant." para que el selector se lea limpio.
        display = m.get("name") or mid.replace("lamb_assistant.", "asistente ")
        models.append({"id": mid, "name": display})
    return models


def stream_chat(model: str, messages: list[dict]) -> Iterator[str]:
    """Genera fragmentos de texto del asistente desde un chat en streaming.

    Solo se envían model/messages/stream — es exactamente lo que la fachada de
    LAMB reenvía hoy, y todo lo que necesita un chatbot."""
    base, headers = _lamb()
    url = f"{base}/v1/chat/completions"
    payload = {"model": model, "messages": messages, "stream": True}
    with httpx.stream("POST", url, headers=headers, json=payload, timeout=120) as resp:
        resp.raise_for_status()
        for line in resp.iter_lines():
            if not line or not line.startswith("data:"):
                continue
            data = line[len("data:"):].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
                delta = chunk["choices"][0]["delta"].get("content")
                if delta:
                    yield delta
            except (json.JSONDecodeError, KeyError, IndexError):
                continue
