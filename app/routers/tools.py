"""ProjectJudge — páginas y endpoints del flujo de 3 pasos.

1. Rúbrica: pegar/subir, interpretar con IA, revisar y confirmar.
2. Documentos: subir informe + hasta 2 referencias, ver resumen/estimación, evaluar.
3. Resultados: ficha, valoración global, apartados, checks, próximos pasos, síntesis.

Rutas /demo/* permiten probar sin LMS; /tools/* son las de producción (sesión LTI).
"""

from __future__ import annotations

import json
from fastapi import APIRouter, Request, UploadFile, File, Form
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.templating import Jinja2Templates

from .. import sessions
from ..tools import extract, evaluate, report
from ..tools.ai import DEFAULT_MODEL, JsonFallbackClient, build_chain

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

# Almacenamiento en memoria por sesión (demo usa la clave "demo")
_SESSIONS: dict[str, dict] = {}


def _key(request: Request, demo: bool) -> str:
    return "demo" if demo else sessions.resolve_session(request)["token"]


def _state(request: Request, demo: bool) -> dict:
    key = _key(request, demo)
    if key not in _SESSIONS:
        _SESSIONS[key] = {"rubric": None, "document": None, "references": [], "report": None}
    return _SESSIONS[key]


def _ctx(request: Request, demo: bool, paso: str) -> dict:
    token = "demo" if demo else sessions.resolve_session(request)["token"]
    return {"session_token": token, "paso": paso}


# ---------------------------------------------------------------------------
# Páginas
# ---------------------------------------------------------------------------

@router.get("/tools", response_class=HTMLResponse)
def tools_selector(request: Request):
    return templates.TemplateResponse(request, "projectjudge.html", _ctx(request, False, "rubrica"))

@router.get("/demo/projectjudge", response_class=HTMLResponse)
def demo_page(request: Request):
    return templates.TemplateResponse(request, "projectjudge.html", _ctx(request, True, "rubrica"))


# ---------------------------------------------------------------------------
# Paso 1: Rúbrica
# ---------------------------------------------------------------------------

@router.post("/demo/rubrica/archivo")
async def demo_rubrica_archivo(request: Request, file: UploadFile = File(...)):
    data = await file.read()
    try:
        text = extract.read_rubric_file(file.filename or "rubrica", data)
        return JSONResponse({"ok": True, "text": text})
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


@router.post("/demo/probar-clave")
async def demo_probar_clave(request: Request):
    b = await request.json()
    api_key = b.get("api_key", "")
    if not api_key:
        return JSONResponse({"ok": False, "error": "Introduce tu API key."}, status_code=400)
    try:
        from ..tools.ai import generate_json_with_retry, build_chain
        generate_json_with_retry(
            api_key, build_chain(b.get("model", DEFAULT_MODEL))[0],
            "Responde {\"ok\": true}",
            {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]},
        )
        return JSONResponse({"ok": True})
    except Exception as e:
        return JSONResponse({"ok": False, "error": f"{type(e).__name__}: {e}"}, status_code=400)


@router.post("/demo/rubrica/interpretar")
async def demo_rubrica_interpretar(request: Request):
    b = await request.json()
    api_key = b.get("api_key", "")
    if not api_key:
        return JSONResponse({"error": "Introduce tu API key de Gemini en la barra lateral."}, status_code=400)
    try:
        rubrica = evaluate.parse_rubric(b.get("text", ""), JsonFallbackClient(api_key, build_chain(b.get("model", DEFAULT_MODEL))))
        _state(request, True)["rubrica"] = rubrica
        return JSONResponse({"ok": True, "rubrica": rubrica})
    except Exception as e:
        return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=400)


@router.post("/demo/rubrica/confirmar")
async def demo_rubrica_confirmar(request: Request):
    b = await request.json()
    _state(request, True)["rubrica"] = b.get("rubrica")
    return JSONResponse({"ok": True})


# ---------------------------------------------------------------------------
# Paso 2: Documentos
# ---------------------------------------------------------------------------

@router.post("/demo/documento/subir")
async def demo_documento_subir(request: Request, file: UploadFile = File(...)):
    data = await file.read()
    try:
        doc = extract.extract_document(file.filename or "informe", data)
        _state(request, True)["document"] = doc
        st = _state(request, True)
        return JSONResponse({
            "ok": True,
            "resumen": {"fileName": doc["fileName"], "secciones": len(doc["sections"]),
                        "figuras": len(doc["figures"]), "palabras": doc["stats"]["words"],
                        "warnings": doc["warnings"],
                        "titulos": [{"title": s["title"], "text": s["text"][:100]} for s in doc["sections"]]},
            "estimacion": evaluate.estimate(doc, st["references"]),
        })
    except Exception as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=400)


@router.post("/demo/referencia/anadir")
async def demo_referencia_anadir(request: Request, file: UploadFile = File(...)):
    st = _state(request, True)
    if len(st["references"]) >= 2:
        return JSONResponse({"error": "Máximo 2 informes de referencia."}, status_code=400)
    try:
        data = await file.read()
        doc = extract.extract_document(file.filename or "referencia", data)
        st["references"].append({
            "fileName": doc["fileName"], "format": doc["format"],
            "text": doc["text"][:10000], "stats": doc["stats"],
        })
        return JSONResponse({"ok": True, "referencias": len(st["references"])})
    except Exception as e:
        return JSONResponse({"error": f"No se pudo añadir la referencia: {e}"}, status_code=400)


@router.post("/demo/referencia/quitar")
async def demo_referencia_quitar(request: Request):
    b = await request.json()
    st = _state(request, True)
    st["references"] = [r for r in st["references"] if r["fileName"] != b.get("fileName")]
    return JSONResponse({"ok": True, "referencias": len(st["references"])})


@router.post("/demo/evaluar")
async def demo_evaluar(request: Request):
    b = await request.json()
    st = _state(request, True)
    if not st.get("rubrica") or not st.get("document"):
        return JSONResponse({"error": "Faltan la rúbrica o el informe."}, status_code=400)
    api_key = b.get("api_key", "")
    if not api_key:
        return JSONResponse({"error": "Introduce tu API key de Gemini en la barra lateral."}, status_code=400)
    try:
        histories = []
        def on_progress(p):
            histories.append(p)
        result = evaluate.orchestrate(
            api_key, b.get("model", DEFAULT_MODEL), st["document"], st["references"],
            st["rubrica"], on_progress=on_progress,
        )
        st["report"] = result
        return JSONResponse({"ok": True, "report": result})
    except Exception as e:
        return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=400)


# ---------------------------------------------------------------------------
# Paso 3: Resultados y exportación
# ---------------------------------------------------------------------------

@router.get("/demo/informe")
def demo_informe(request: Request):
    st = _state(request, True)
    if not st.get("report"):
        return JSONResponse({"error": "No hay informe evaluado."}, status_code=404)
    return JSONResponse(st["report"])


@router.get("/demo/exportar/md")
def demo_export_md(request: Request):
    st = _state(request, True)
    if not st.get("report"):
        return Response("No hay informe", status_code=404)
    md = report.to_markdown(st["report"])
    nombre = st["report"]["document"]["fileName"].rsplit(".", 1)[0] + "-evaluacion.md"
    return Response(md, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@router.get("/demo/exportar/docx")
def demo_export_docx(request: Request):
    st = _state(request, True)
    if not st.get("report"):
        return Response("No hay informe", status_code=404)
    data = report.to_docx_bytes(st["report"])
    nombre = st["report"]["document"]["fileName"].rsplit(".", 1)[0] + "-evaluacion.docx"
    return Response(data,
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@router.post("/demo/reset")
async def demo_reset(request: Request):
    _SESSIONS["demo"] = {"rubric": None, "document": None, "references": [], "report": None}
    return JSONResponse({"ok": True})
