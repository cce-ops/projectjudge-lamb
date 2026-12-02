"""Generación de informes — portada de src/lib/report/*.ts."""

from __future__ import annotations

from typing import Any

from .evaluate import display_title
from .sections import format_group_weight


def build_report_blocks(view: dict[str, Any]) -> list[dict[str, Any]]:
    synth = view["synthesis"]
    doc = view["document"]
    rubric = view["rubric"]
    titles = [display_title(view, s) for s in view["sections"] if s.get("evaluated")]
    pending = [s for s in view["sections"] if not s.get("evaluated")]

    blocks: list[dict[str, Any]] = []
    header = [
        f"Valoración global: {synth['overallAssessment']}",
        synth.get("summary", ""),
        f"Rúbrica: {rubric.get('source','')} · Modelo: {view.get('model','')} · {view.get('createdAt','')}",
        f"Documento: {doc['format']}, {doc['stats'].get('words',0)} palabras, "
        f"{doc['stats'].get('figuresUsed',0)} figuras usadas en {len(titles)} apartados evaluados",
    ]
    if synth.get("about"):
        header.append(f"De qué trata: {synth['about']}")
    header.append(f"Estructura detectada: {' · '.join(titles)}" +
                  (f"… y {len(pending)} apartado más sin evaluar." if len(pending) == 1 else
                   f"… y {len(pending)} apartados más sin evaluar." if pending else ""))
    header.append(f"Mapa: {view['map'].get('summary','')}")
    blocks.append({"heading": f"Informe: {doc['fileName']} — {synth['overallAssessment']}", "paragraphs": header})

    criteria_by_id = {c["id"]: c for c in rubric["criteria"]}
    for s in view["sections"]:
        if not s.get("evaluated"):
            continue
        paras = []
        for c in s["criteria"]:
            if not c.get("evaluable"):
                continue
            crit = criteria_by_id.get(c["criterionId"], {})
            weight = format_group_weight(crit)
            suffix = f" [{weight}]" if weight else ""
            line = f"{c['score']}/{c['maxScore']}{suffix}. {c.get('feedback','')}".strip()
            if c.get("evidence"):
                line += f" Evidencia: {c['evidence']}"
            paras.append(line)
        if s.get("strengths"):
            paras.append("Fortalezas: " + "; ".join(s["strengths"]))
        if s.get("improvements"):
            paras.append("Mejoras: " + "; ".join(s["improvements"]))
        blocks.append({"heading": f"Apartado: {display_title(view, s)}", "paragraphs": paras})

    if pending:
        blocks.append({
            "heading": f"Apartados no evaluados ({len(pending)})",
            "paragraphs": [f"{display_title(view, s)}: {s.get('error','')}" for s in pending],
        })

    absent = [s["slot"]["label"] for s in view["map"]["slots"] if not s["present"]]
    if absent:
        blocks.append({
            "heading": "Apartados ausentes",
            "paragraphs": [f"{label}: no detectado en el documento." for label in absent],
        })

    if view.get("checks"):
        blocks.append({
            "heading": "Comprobaciones",
            "paragraphs": [("✓ " if c["passed"] else "⚠ ") + c["message"] for c in view["checks"]] +
                          ["Comprobaciones mecánicas sobre el documento, sin intervención de la IA."],
        })

    if synth.get("nextSteps"):
        blocks.append({"heading": "Para subir de nivel", "paragraphs": synth["nextSteps"]})

    final = [synth.get("summary", "")]
    if synth.get("strengths"):
        final.append("Fortalezas: " + "; ".join(synth["strengths"]))
    if synth.get("improvements"):
        final.append("Mejoras: " + "; ".join(synth["improvements"]))
    if synth.get("coherenceNotes"):
        final.append("Coherencia: " + "; ".join(synth["coherenceNotes"]))
    if synth.get("referenceComparison"):
        final.append("Comparación con referencias: " + synth["referenceComparison"])
    blocks.append({"heading": "Síntesis global", "paragraphs": final})
    return blocks


def to_markdown(view: dict[str, Any]) -> str:
    synth, doc = view["synthesis"], view["document"]
    out = [f"# Informe: {doc['fileName']} — {synth['overallAssessment']}\n"]
    out.append("## Ficha del informe\n")
    out.append(f"- **Archivo:** {doc['fileName']}")
    out.append(f"- **Rúbrica:** {view['rubric'].get('source','')}")
    out.append(f"- **Modelo y fecha:** {view.get('model','')} · {view.get('createdAt','')}")
    out.append(f"- **Contenido:** {len([s for s in view['sections'] if s.get('evaluated')])} apartados evaluados")
    if synth.get("about"):
        out.append(f"- **De qué trata:** {synth['about']}")
    out.append("\n## Evaluación por apartados\n")
    criteria_by_id = {c["id"]: c for c in view["rubric"]["criteria"]}
    for s in view["sections"]:
        if not s.get("evaluated"):
            continue
        out.append(f"### {s.get('title') or s['sectionId']}")
        for c in s["criteria"]:
            crit = criteria_by_id.get(c["criterionId"], {})
            weight = format_group_weight(crit)
            suffix = f" [{weight}]" if weight else ""
            line = f"- {crit.get('name', c['criterionId'])}: {c['score']}/{c['maxScore']}{suffix}."
            if c.get("feedback"):
                line += f" {c['feedback']}"
            if c.get("evidence"):
                line += f" Evidencia: {c['evidence']}"
            out.append(line)
        if s.get("strengths"):
            out.append("**Puntos fuertes:** " + "; ".join(s["strengths"]))
        if s.get("improvements"):
            out.append("**Mejoras:** " + "; ".join(s["improvements"]))
        out.append("")
    if view.get("checks"):
        out.append("## Comprobaciones\n")
        for c in view["checks"]:
            out.append(f"- {'✓' if c['passed'] else '⚠'} {c['message']}")
        out.append("")
    out.append("## Coherencia y comparación\n")
    out.append(synth.get("summary", ""))
    for n in synth.get("coherenceNotes", []):
        out.append(f"- {n}")
    out.append(f"Comparación con referencias: {synth.get('referenceComparison','')}")
    return "\n".join(out)


def to_docx_bytes(view: dict[str, Any]) -> bytes:
    """Genera un DOCX válido sin dependencias externas (Office Open XML mínimo)."""
    from xml.sax.saxutils import escape
    import zipfile
    import io

    def para(text: str, heading: bool = False) -> str:
        style = '<w:pPr><w:pStyle w:val="Heading1"/></w:pPr>' if heading else ""
        return f"<w:p>{style}<w:r><w:t xml:space=\"preserve\">{escape(str(text))}</w:t></w:r></w:p>"

    body = ""
    for block in build_report_blocks(view):
        body += para(block["heading"], heading=True)
        for p in block["paragraphs"]:
            body += para(p)

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document_xml)
    return buf.getvalue()
