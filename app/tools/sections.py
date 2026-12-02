"""Plantilla de 13 apartados de ingeniería y comprobaciones mecánicas.

Portado de src/lib/templates/sections.ts y src/lib/report/checks.ts.
"""

from __future__ import annotations

import re
from typing import Any

TEMPLATE_SLOTS = [
    {"id": "antecedentes", "label": "Antecedentes y contexto", "description": "Estado del arte, revisión bibliográfica, marco teórico"},
    {"id": "objetivos", "label": "Objetivos", "description": "Objetivo general y específicos, alcance"},
    {"id": "alcance", "label": "Alcance", "description": "Límites del proyecto, inclusiones y exclusiones"},
    {"id": "metodologia", "label": "Metodología", "description": "Procedimientos, herramientas, datos"},
    {"id": "diseno", "label": "Diseño y desarrollo", "description": "Solución propuesta, arquitectura, prototipos"},
    {"id": "planificacion", "label": "Planificación", "description": "Cronograma, hitos, recursos asignados"},
    {"id": "presupuesto", "label": "Presupuesto", "description": "Estimación de costes, presupuesto desglosado"},
    {"id": "ambiental", "label": "Impacto ambiental", "description": "Evaluación, mitigación, cumplimiento normativo ambiental"},
    {"id": "normativa", "label": "Normativa aplicable", "description": "Reglamentos, códigos, estándares"},
    {"id": "riesgos", "label": "Análisis de riesgos", "description": "Identificación, valoración, planes de contingencia"},
    {"id": "conclusiones", "label": "Conclusiones y líneas futuras", "description": "Resultados, recomendaciones, trabajo futuro"},
    {"id": "bibliografia", "label": "Bibliografía", "description": "Referencias documentadas"},
    {"id": "anexos", "label": "Anexos", "description": "Material complementario, datos brutos, certificados"},
]


def _norm(s: str) -> str:
    return (s.lower().replace("á", "a").replace("é", "e").replace("í", "i")
            .replace("ó", "o").replace("ú", "u").replace("ü", "u").replace("ñ", "n"))


def find_slot_by_keywords(title: str) -> str | None:
    n = _norm(title)
    for slot in TEMPLATE_SLOTS:
        words = [slot["id"], _norm(slot["label"])] + [_norm(w) for w in re.split(r"[, ]+", slot["description"])]
        words = [w for w in words if len(w) >= 4]
        if any(w in n for w in words):
            return slot["id"]
    return None


def find_figure_citations(text: str) -> list[int]:
    nums = {int(n) for n in re.findall(r"(?:Figura|Fig\.)\s*(\d+)", text, re.IGNORECASE)
            if 0 < int(n) < 1000}
    return sorted(nums)


def cited_numbers(text: str, pattern: str) -> list[int]:
    nums = {int(n) for n in re.findall(pattern, text, re.IGNORECASE) if 0 < int(n) < 1000}
    return sorted(nums)


def missing_in_sequence(cited: list[int]) -> list[int]:
    if not cited:
        return []
    return [n for n in range(1, cited[-1] + 1) if n not in cited]


def build_checks(text: str, figures_detected: int) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    figures = find_figure_citations(text)
    if figures:
        gaps = missing_in_sequence(figures)
        checks.append({
            "id": "figuras-citadas", "passed": figures_detected >= len(figures),
            "message": f"Figuras citadas en el texto: {', '.join(map(str, figures))} ({len(figures)}); imágenes detectadas en el documento: {figures_detected}.",
        })
        if gaps:
            checks.append({
                "id": "figuras-huecos", "passed": False,
                "message": f"La numeración de figuras salta los números: {', '.join(map(str, gaps))}. Revisa que estén todas citadas e incluidas.",
            })

    tables = cited_numbers(text, r"Tabla\s*(\d+)")
    if tables:
        checks.append({
            "id": "tablas-citadas", "passed": True,
            "message": f"Tablas citadas en el texto: {', '.join(map(str, tables))} ({len(tables)}).",
        })
        gaps_t = missing_in_sequence(tables)
        if gaps_t:
            checks.append({
                "id": "tablas-huecos", "passed": False,
                "message": f"La numeración de tablas salta los números: {', '.join(map(str, gaps_t))}. Revisa que estén todas citadas e incluidas.",
            })

    comma = len(re.findall(r"\d,\d", text))
    dot = len(re.findall(r"\d\.\d", text))
    if comma >= 2 and dot >= 2:
        checks.append({
            "id": "decimales", "passed": False,
            "message": f"Se mezclan coma y punto como separador decimal ({comma} con coma, {dot} con punto). Unifica el formato en todo el documento.",
        })
    return checks


def merge_tiny_sections(sections: list[dict[str, Any]], min_chars: int = 300) -> list[dict[str, Any]]:
    """Descarta cabeceras sueltas y absorbe fragmentos sin título en la sección anterior."""
    result: list[dict[str, Any]] = []
    for s in sections:
        title = (s.get("title") or "").strip()
        text = (s.get("text") or "").strip()
        if not title and len(text) < 10:
            continue
        if not title and len(text) < min_chars and result:
            result[-1]["text"] += "\n\n" + s["text"]
            result[-1]["figureIds"] = list(result[-1].get("figureIds", [])) + list(s.get("figureIds", []))
            continue
        result.append(dict(s))
    return result


def format_group_weight(criterion: dict[str, Any]) -> str | None:
    group = criterion.get("group")
    weight = criterion.get("weight")
    if group and isinstance(weight, (int, float)):
        return f"{group} · {weight}%"
    if group:
        return group
    return None
