"""Evaluación con IA — portada de src/lib/evaluation/*.ts y rubric/parseRubric.ts.

Flujo: parse_rubric -> build_document_map -> evaluate_sections -> synthesize.
Todas las llamadas usan JsonFallbackClient (reintentos + cambio de modelo).
"""

from __future__ import annotations

import datetime as _dt
import random
import string
from typing import Any, Callable

from . import sections as sec
from .ai import JsonFallbackClient, build_chain

MAX_SECTIONS = 20
MAX_SECTION_CHARS = 6000
MAX_REFERENCE_CHARS = 10000
MAX_FIGURES_PER_SECTION = 3
MAX_CONSECUTIVE_FAILURES = 3


RUBRIC_SCHEMA = {
    "type": "object",
    "properties": {
        "criteria": {"type": "array", "items": {"type": "object", "properties": {
            "id": {"type": "string"}, "name": {"type": "string"},
            "description": {"type": "string"}, "maxScore": {"type": "number"},
            "group": {"type": "string"}, "weight": {"type": "number"},
            "levels": {"type": "array", "items": {"type": "object", "properties": {
                "label": {"type": "string"}, "descriptor": {"type": "string"},
                "score": {"type": "number"},
            }, "required": ["label", "descriptor", "score"]}},
        }, "required": ["id", "name", "maxScore", "levels"]}},
        "scale": {"type": "object", "properties": {
            "min": {"type": "number"}, "max": {"type": "number"}},
            "required": ["min", "max"]},
        "source": {"type": "string"},
    },
    "required": ["criteria", "scale", "source"],
}

MAP_SCHEMA = {
    "type": "object",
    "properties": {
        "slots": {"type": "array", "items": {"type": "object", "properties": {
            "slotId": {"type": "string"}, "present": {"type": "boolean"},
            "sectionId": {"type": "string"},
        }, "required": ["slotId", "present", "sectionId"]}},
        "summary": {"type": "string"},
        "titles": {"type": "array", "items": {"type": "object", "properties": {
            "sectionId": {"type": "string"}, "title": {"type": "string"}},
            "required": ["sectionId", "title"]}},
    },
    "required": ["slots", "summary", "titles"],
}

SECTION_SCHEMA = {
    "type": "object",
    "properties": {
        "criteria": {"type": "array", "items": {"type": "object", "properties": {
            "criterionId": {"type": "string"}, "score": {"type": "number"},
            "maxScore": {"type": "number"}, "evidence": {"type": "string"},
            "feedback": {"type": "string"}, "evaluable": {"type": "boolean"},
            "motivo": {"type": "string"},
        }, "required": ["criterionId", "score", "maxScore", "evidence", "feedback", "evaluable"]}},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "improvements": {"type": "array", "items": {"type": "string"}},
        "figureNotes": {"type": "array", "items": {"type": "object", "properties": {
            "figureId": {"type": "string"}, "note": {"type": "string"}},
            "required": ["figureId", "note"]}},
    },
    "required": ["criteria", "strengths", "improvements", "figureNotes"],
}

SYNTHESIS_SCHEMA = {
    "type": "object",
    "properties": {
        "overallAssessment": {"type": "string", "enum": ["Correcto", "Mejorable", "Insuficiente"]},
        "summary": {"type": "string"},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "improvements": {"type": "array", "items": {"type": "string"}},
        "coherenceNotes": {"type": "array", "items": {"type": "string"}},
        "referenceComparison": {"type": "string"},
        "about": {"type": "string"},
        "nextSteps": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["overallAssessment", "summary", "strengths", "improvements",
                 "coherenceNotes", "referenceComparison", "about", "nextSteps"],
}


# ---------------------------------------------------------------------------
# Rúbrica
# ---------------------------------------------------------------------------

def parse_rubric(text: str, client: JsonFallbackClient,
                 on_attempt: Callable | None = None) -> dict[str, Any]:
    prompt = (
        f"Rubrica: {text}\n\n"
        "Si la rúbrica organiza los criterios en categorías o bloques con un peso "
        "porcentual (por ejemplo, Cálculos 30%), indica para cada criterio su categoría "
        '("group") y su peso en tanto por ciento ("weight"). Si no hay pesos, omítelos.'
    )
    result = client.generate_json(prompt, RUBRIC_SCHEMA, on_attempt=on_attempt)
    criteria = result.get("criteria") or []
    scale = result.get("scale") or {"min": 0, "max": 10}
    for c in criteria:
        if not c.get("maxScore") or c["maxScore"] <= 0:
            c["maxScore"] = 10
        if not c.get("levels"):
            c["levels"] = [{"label": "Aprobado", "descriptor": "Cumple el criterio",
                            "score": c["maxScore"]}]
        c["description"] = c.get("description") or ""
        g = c.get("group")
        c["group"] = g.strip()[:60] if isinstance(g, str) and g.strip() else None
        w = c.get("weight")
        c["weight"] = w if isinstance(w, (int, float)) and 0 <= w <= 100 else None
    return {
        "criteria": criteria, "scale": scale,
        "source": result.get("source") or "Manual",
        "fingerprint": text[:20].strip(), "notes": "",
    }


# ---------------------------------------------------------------------------
# Mapa de apartados
# ---------------------------------------------------------------------------

def build_document_map(document: dict[str, Any], client: JsonFallbackClient,
                       on_attempt: Callable | None = None) -> dict[str, Any]:
    ids = ", ".join(s["id"] for s in sec.TEMPLATE_SLOTS)
    listing = "\n".join(f"- [{s['id']}] {s.get('title') or '(sin título)'}" for s in document["sections"])
    prompt = (
        "Analiza el informe y asigna cada sección a un apartado de ingeniería.\n"
        f"Apartados disponibles: {ids}.\n"
        f"Secciones del documento:\n{listing}\n\n"
        "Devuelve también, para cada sección detectada, un título corto y descriptivo "
        "(máximo 60 caracteres). Si el título original ya es descriptivo, consérvalo; "
        "si está vacío o es un resto de paginación, propón uno a partir de su contenido."
    )
    result = client.generate_json(prompt, MAP_SCHEMA, on_attempt=on_attempt)

    proposed = {}
    for t in result.get("titles") or []:
        sid, title = t.get("sectionId"), t.get("title")
        if isinstance(title, str) and title.strip():
            proposed[sid] = title.strip()[:60]

    titles = []
    for s in document["sections"]:
        raw = proposed.get(s["id"], s.get("title") or "")
        titles.append({"sectionId": s["id"], "title": (str(raw).strip()[:60] or s["id"])})

    ia_slots = {s.get("slotId"): s for s in (result.get("slots") or [])}
    slots = []
    for slot in sec.TEMPLATE_SLOTS:
        data = ia_slots.get(slot["id"])
        present = bool(data and data.get("present"))
        section_id = data.get("sectionId") if present else None
        if not section_id:
            for s in document["sections"]:
                if sec.find_slot_by_keywords(s.get("title") or "") == slot["id"]:
                    present, section_id = True, s["id"]
                    break
        slots.append({"slot": slot, "present": present, "sectionId": section_id or None})

    return {"slots": slots, "summary": result.get("summary") or "Resumen no disponible.", "titles": titles}


def display_title(view: dict[str, Any], s: dict[str, Any]) -> str:
    for t in view["map"].get("titles", []):
        if t["sectionId"] == s.get("sectionId"):
            return t["title"] or s.get("title") or s["sectionId"]
    return (s.get("title") or "").strip() or s.get("sectionId", "")


# ---------------------------------------------------------------------------
# Evaluación por secciones
# ---------------------------------------------------------------------------

def _not_evaluated(section: dict[str, Any], criteria: list, error: str) -> dict[str, Any]:
    return {
        "sectionId": section["id"], "title": section.get("title") or "",
        "slotId": None, "criteria": [
            {"criterionId": c["id"], "score": 0, "maxScore": c["maxScore"],
             "evidence": "", "feedback": "No evaluado por error.", "evaluable": True,
             "evaluated": False, "error": error}
            for c in criteria
        ] if criteria else [],
        "strengths": [], "improvements": [], "figureNotes": [],
        "evaluated": False, "error": error,
    }


def evaluate_sections(document: dict[str, Any], rubric: dict[str, Any],
                      doc_map: dict[str, Any], client: JsonFallbackClient,
                      on_progress: Callable | None = None,
                      should_abort: Callable | None = None) -> list[dict[str, Any]]:
    merged = sec.merge_tiny_sections(document["sections"])
    with_content = [s for s in merged if (s.get("text") or "").strip()]
    ordered = sorted(with_content, key=lambda s: len(s.get("text") or ""), reverse=True)
    chosen = {s["id"] for s in ordered[:MAX_SECTIONS]}
    to_eval = [s for s in merged if s["id"] in chosen]

    results = []
    consecutive_failures = 0
    aborted = False
    total = len(to_eval)

    for idx, section in enumerate(to_eval):
        if should_abort and should_abort():
            results.append(_not_evaluated(section, rubric["criteria"], "Evaluación cancelada por el usuario."))
            continue
        if aborted:
            results.append(_not_evaluated(section, rubric["criteria"],
                "Evaluación interrumpida: la IA falló repetidamente (posible cuota agotada). Inténtalo más tarde."))
            continue

        if on_progress:
            on_progress({"phase": "sections", "done": idx, "total": total,
                         "sectionIndex": idx, "sectionTotal": total,
                         "sectionTitle": section.get("title") or f"Sección {idx+1}"})

        criteria_list = "\n".join(
            f"- {c['name']} (id: {c['id']}, 0-{c['maxScore']})" for c in rubric["criteria"]
        )
        text = section.get("text") or ""
        truncated = text[:MAX_SECTION_CHARS] + "[…]" if len(text) > MAX_SECTION_CHARS else text
        prompt = (
            f'Evalúa la sección "{section.get("title") or ""}" del informe según los criterios:\n'
            f"{criteria_list}\n"
            f"Texto de la sección (recortado si es largo):\n{truncated}\n\n"
            "Responde un objeto por criterio con su \"criterionId\" EXACTO de la lista. "
            "Valora únicamente el texto aportado: solo indica falta de contenido si el texto "
            "de la sección está realmente vacío. Si un criterio no se puede valorar con el "
            'contenido de esta sección ni del documento aportado, márcalo con "evaluable": '
            'false y explica el motivo en "motivo".'
        )

        try:
            data = client.generate_json(prompt, SECTION_SCHEMA)
            consecutive_failures = 0
            normalized = []
            by_id = {c["id"]: c for c in rubric["criteria"]}
            by_name = {c["name"]: c for c in rubric["criteria"]}
            for c in data.get("criteria") or []:
                cid = c.get("criterionId")
                crit = by_id.get(cid) or by_name.get(cid)
                real_id = crit["id"] if crit else cid
                max_score = c.get("maxScore") or (crit["maxScore"] if crit else rubric["scale"]["max"])
                score = max(0, min(float(c.get("score", 0)), float(max_score)))
                normalized.append({
                    "criterionId": real_id, "score": score, "maxScore": max_score,
                    "evidence": c.get("evidence") or "", "feedback": c.get("feedback") or "",
                    "evaluable": c.get("evaluable") is not False,
                    "motivo": c.get("motivo") if isinstance(c.get("motivo"), str) and c["motivo"].strip() else None,
                    "evaluated": True,
                })
            slot_id = None
            for s in doc_map["slots"]:
                if s["sectionId"] == section["id"]:
                    slot_id = s["slot"]["id"]
                    break
            results.append({
                "sectionId": section["id"], "title": section.get("title") or "",
                "slotId": slot_id, "criteria": normalized,
                "strengths": [x for x in (data.get("strengths") or []) if isinstance(x, str)],
                "improvements": [x for x in (data.get("improvements") or []) if isinstance(x, str)],
                "figureNotes": data.get("figureNotes") or [], "evaluated": True,
            })
        except Exception as e:
            consecutive_failures += 1
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                aborted = True
            results.append(_not_evaluated(section, rubric["criteria"], f"{type(e).__name__}: {e}"))

    # Secciones omitidas por límite
    for s in merged:
        if s["id"] not in chosen:
            results.append(_not_evaluated(s, [], "No evaluada: excede el límite de secciones."))
    return results


# ---------------------------------------------------------------------------
# Síntesis
# ---------------------------------------------------------------------------

def synthesize(rubric: dict[str, Any], doc_map: dict[str, Any],
               section_results: list[dict[str, Any]], reference_labels: list[str],
               client: JsonFallbackClient,
               on_attempt: Callable | None = None) -> dict[str, Any]:
    evaluated = [s for s in section_results if s.get("evaluated")]
    if not evaluated:
        raise RuntimeError("No hay secciones evaluadas para sintetizar.")

    criteria_summary = "; ".join(f"{c['name']} (0-{c['maxScore']})" for c in rubric["criteria"])
    lines = []
    for s in section_results:
        if s.get("evaluated"):
            parts = ",".join(f"{c['criterionId']}:{c['score']}/{c['maxScore']}" for c in s["criteria"])
            lines.append(f"- {s.get('title') or s['sectionId']} [{s.get('slotId') or 'sin apartado'}]: {parts}")
        else:
            lines.append(f"- {s.get('title') or s['sectionId']}: NO EVALUADA ({s.get('error') or 'límite de secciones'})")
    sections_summary = "\n".join(lines)
    reference_note = ("Referencia(s): " + ", ".join(reference_labels) + ".") if reference_labels else "Sin informes de referencia."
    map_summary = ", ".join(f"{s['slot']['id']}:{'presente' if s['present'] else 'ausente'}" for s in doc_map["slots"])

    prompt = (
        "Eres un profesor de Proyectos de Ingeniería. A partir de la evaluación estructurada, "
        "genera una síntesis cualitativa.\n\n"
        f"Criterios evaluados: {criteria_summary}\n\n"
        f"Secciones evaluadas:\n{sections_summary}\n\n"
        f"{reference_note}\n\n"
        f"Mapa de apartados: {map_summary}\n"
        f"Resumen del documento: {doc_map['summary']}\n\n"
        "Instrucciones:\n"
        '- overallAssessment debe ser EXACTAMENTE una de: "Correcto", "Mejorable", "Insuficiente".\n'
        "- No incluyas ninguna nota numérica global; solo puntuaciones por criterio.\n"
        "- about: describe en 2-3 frases de qué trata el informe evaluado (tema, alcance y estructura), sin valorarlo.\n"
        "- nextSteps: como máximo 3 acciones concretas y priorizadas que permitan subir de nivel en la próxima entrega.\n"
        "- Escribe en español, 2-3 frases de resumen, fortalezas, mejoras, coherencia entre apartados y comparación con referencias."
    )
    data = client.generate_json(prompt, SYNTHESIS_SCHEMA, on_attempt=on_attempt)
    overall = data.get("overallAssessment")
    if overall not in ("Correcto", "Mejorable", "Insuficiente"):
        raise RuntimeError(f'Valoración global no permitida: "{overall}"')
    steps = [x for x in (data.get("nextSteps") or []) if isinstance(x, str)][:3]
    return {
        "overallAssessment": overall, "summary": data.get("summary") or "",
        "strengths": data.get("strengths") or [], "improvements": data.get("improvements") or [],
        "coherenceNotes": data.get("coherenceNotes") or [],
        "referenceComparison": data.get("referenceComparison") or "",
        "about": data.get("about") or "", "nextSteps": steps,
    }


# ---------------------------------------------------------------------------
# Orquestación
# ---------------------------------------------------------------------------

def orchestrate(api_key: str, model: str, document: dict[str, Any],
                references: list[dict[str, Any]], rubric: dict[str, Any],
                on_progress: Callable | None = None,
                should_abort: Callable | None = None) -> dict[str, Any]:
    client = JsonFallbackClient(api_key, build_chain(model))

    if should_abort and should_abort():
        raise RuntimeError("Evaluación cancelada por el usuario.")

    if on_progress:
        on_progress({"phase": "map"})
    doc_map = build_document_map(document, client)

    if should_abort and should_abort():
        raise RuntimeError("Evaluación cancelada por el usuario.")

    section_results = evaluate_sections(document, rubric, doc_map, client, on_progress, should_abort)

    if on_progress:
        on_progress({"phase": "synthesis"})
    labels = [r.get("fileName", "referencia") for r in references]
    synthesis = synthesize(rubric, doc_map, section_results, labels, client)

    report_id = "rep-" + "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
    return {
        "reportId": report_id,
        "createdAt": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "model": model,
        "rubric": rubric,
        "document": {"fileName": document["fileName"], "format": document["format"],
                     "stats": document["stats"]},
        "map": doc_map,
        "sections": section_results,
        "synthesis": synthesis,
        "checks": sec.build_checks(document.get("text", ""), document["stats"].get("figuresUsed", 0)),
    }


def estimate(document: dict[str, Any], references: list[dict[str, Any]]) -> dict[str, Any]:
    merged = sec.merge_tiny_sections(document["sections"])
    n = min(len(merged), MAX_SECTIONS)
    refs = min(len(references), 2)
    chars = sum(min(len(s.get("text") or ""), MAX_SECTION_CHARS) for s in merged[:n])
    refchars = sum(min(len(r.get("text") or ""), MAX_REFERENCE_CHARS) for r in references[:refs])
    figs = min(document.get("stats", {}).get("figuresUsed", 0), MAX_FIGURES_PER_SECTION * n)
    tokens = round((chars + refchars) * 0.25 + figs * 1000)
    return {"calls": 1 + n + 1, "tokens": tokens,
            "truncated": len(document["sections"]) > MAX_SECTIONS}
