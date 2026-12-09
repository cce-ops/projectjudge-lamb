"""Endpoint proxy de análisis con IA.

El frontend envía los archivos (ya extraídos en el navegador) y este endpoint
los reenvía al servicio de IA de la universidad usando credenciales de servidor
configuradas por el administrador en /admin (ia_base_url, ia_api_key, ia_model).

NOTA: el formato de llamada y la URL dependen del proveedor de IA que la
universidad proporcione. A continuación se usa un esquema compatible con
Gemini como plantilla; habrá que adaptar la URL, los encabezados y el cuerpo
de la petición según lo que indique Servicios TI.
"""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
import httpx

from .. import settings_store

router = APIRouter()


def _normalizar_ia_respuesta(data: dict) -> dict:
    obj = data or {}
    simulador = obj.get("simulador") or {}
    feedback = obj.get("feedbackIA") or ""
    errores = obj.get("erroresTypicos") or []
    if not isinstance(errores, list):
        errores = []
    return {
        "simulador": simulador,
        "feedbackIA": str(feedback),
        "erroresTypicos": errores,
    }


@router.post("/api/analizar")
async def api_analizar(request: Request):
    ia_base = settings_store.get("ia_base_url")
    ia_key = settings_store.get("ia_api_key")
    ia_model = settings_store.get("ia_model")

    if not all([ia_base, ia_key, ia_model]):
        return JSONResponse(
            {"error": "Servicio de IA no configurado. Contacte con el administrador (/admin)."},
            status_code=500,
        )

    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Cuerpo de petición inválido."}, status_code=400)

    tarea = body.get("tarea", "inventario")
    archivos = body.get("archivos", [])
    prompt = body.get("prompt", "")
    partes_extra = body.get("partes", [])

    partes = [{"text": prompt}]
    for p in partes_extra:
        if isinstance(p, dict):
            partes.append(p)

    url = f"{ia_base.rstrip('/')}/models/{ia_model}:generateContent?key={ia_key}"

    payload = {
        "contents": [{"parts": partes}],
        "generationConfig": {
            "temperature": 0.3,
            "maxOutputTokens": 1200,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            resp = await client.post(url, json=payload)
    except httpx.RequestError as e:
        return JSONResponse({"error": f"No se pudo contactar con el servicio de IA: {str(e)}"}, status_code=502)

    if resp.status_code >= 400:
        return JSONResponse(
            {"error": f"El servicio de IA respondió {resp.status_code}: {resp.text[:200]}"},
            status_code=502,
        )

    try:
        data = resp.json()
    except Exception:
        return JSONResponse({"error": "Respuesta inválida del servicio de IA."}, status_code=502)

    resultado = _normalizar_ia_respuesta(data)
    return JSONResponse(resultado)


@router.get("/api/healthz")
async def api_healthz():
    return JSONResponse({"status": "ok"})
