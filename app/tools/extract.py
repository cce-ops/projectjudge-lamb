"""Extracción de documentos — portada de src/lib/extract/*.ts.

Formatos soportados para el informe: PDF, DOCX, MD, TXT.
Para rúbricas además: XLSX, CSV (hoja de cálculo -> texto).

Produce el modelo:
    {fileName, format, text, sections:[{id,title,level,text,pageStart,pageEnd,figureIds}],
     figures:[...], warnings:[], stats:{pages?,words,figuresUsed,figuresDiscarded}}
"""

from __future__ import annotations

import io
import re
import zipfile
from typing import Any
from xml.etree import ElementTree as ET

MAX_PAGES = 30
MAX_TEXT_CHARS = 60000
MAX_FIGURES = 60

HEADING_KEYWORDS = [
    "introduccion", "antecedentes", "objetivos", "metodologia", "planificacion",
    "presupuesto", "normativa", "riesgos", "conclusiones", "bibliografia", "anexos",
]


def count_words(text: str) -> int:
    return len([w for w in re.split(r"\s+", text) if w])


def _norm(s: str) -> str:
    return (s.lower().replace("á", "a").replace("é", "e").replace("í", "i")
            .replace("ó", "o").replace("ú", "u").replace("ü", "u").replace("ñ", "n"))


def _looks_like_heading(line: str) -> bool:
    s = line.strip()
    if not s or len(s) > 90:
        return False
    if re.match(r"^\d+(\.\d+)*[.)]?\s+\S", s) and not re.match(r"^\d{4}\s*\[", s):
        return True
    if s.isupper() and len(s) < 60 and re.search(r"[A-ZÁÉÍÓÚÜÑ]", s):
        return True
    n = _norm(s)
    return any(k in n for k in HEADING_KEYWORDS)


def extract_markdown(file_name: str, data: bytes, fmt: str) -> dict[str, Any]:
    text = data.decode("utf-8", errors="replace")
    sections: list[dict[str, Any]] = []
    warnings: list[str] = []
    lines = text.splitlines()
    current: dict[str, Any] | None = None

    for line in lines:
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            current = {
                "id": f"sec-{len(sections)}", "title": m.group(2).strip(),
                "level": len(m.group(1)), "text": "", "figureIds": [],
            }
            sections.append(current)
        elif "![" in line:
            warnings.append("Las imágenes externas por URL no se incluyen en la evaluación.")
            if current is not None:
                current["text"] += line + "\n"
            else:
                current = {"id": "sec-0", "title": "", "level": 0, "text": line + "\n", "figureIds": []}
                sections.append(current)
        else:
            if current is None:
                current = {"id": "sec-0", "title": "", "level": 0, "text": "", "figureIds": []}
                sections.append(current)
            current["text"] += line + "\n"

    if not any(s["title"] for s in sections) and sections:
        warnings.append("El documento no contiene encabezados; se ha tratado como una única sección.")
        sections = [{
            "id": "sec-0", "title": "", "level": 0,
            "text": "\n".join(s["text"] for s in sections), "figureIds": [],
        }]

    return {
        "fileName": file_name, "format": fmt, "text": text, "sections": sections,
        "figures": [], "warnings": list(dict.fromkeys(warnings)),
        "stats": {"words": count_words(text), "figuresUsed": 0, "figuresDiscarded": 0},
    }


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def extract_docx(file_name: str, data: bytes) -> dict[str, Any]:
    sections: list[dict[str, Any]] = []
    warnings: list[str] = []
    current: dict[str, Any] | None = None

    with zipfile.ZipFile(io.BytesIO(data)) as z:
        xml = z.read("word/document.xml")
        media = [n for n in z.namelist() if n.startswith("word/media/")]

    root = ET.fromstring(xml)
    for p in root.iter(_W + "p"):
        pstyle = p.find(f"{_W}pPr/{_W}pStyle")
        val = pstyle.get(_W + "val", "") if pstyle is not None else ""
        is_heading = val.lower().startswith("heading")
        if is_heading:
            level = int(re.sub(r"[^0-9]", "", val) or 1)
            current = {
                "id": f"sec-{len(sections)}", "title": "".join(t.text or "" for t in p.iter(_W + "t")),
                "level": level, "text": "", "figureIds": [], "pageStart": 0, "pageEnd": 0,
            }
            sections.append(current)
        else:
            txt = "".join(t.text or "" for t in p.iter(_W + "t"))
            if txt.strip():
                if current is None:
                    current = {"id": "sec-0", "title": "", "level": 0, "text": "", "figureIds": []}
                    sections.append(current)
                    warnings.append("El documento no contiene encabezados; se ha tratado como una única sección.")
                current["text"] += txt + "\n"

    text = "\n".join(f"{s['title']}: {s['text']}" for s in sections) if sections else ""
    return {
        "fileName": file_name, "format": "docx", "text": text, "sections": sections,
        "figures": [], "warnings": list(dict.fromkeys(warnings)),
        "stats": {"words": count_words(text), "figuresUsed": 0,
                  "figuresDiscarded": len(media), "mediaFound": len(media)},
    }


def extract_pdf(file_name: str, data: bytes) -> dict[str, Any]:
    """Extrae texto y figuras de un PDF con pdfplumber/PyMuPDF si está disponible."""
    warnings: list[str] = []
    text = ""
    pages_count = 0

    try:
        import fitz  # PyMuPDF
        doc = fitz.open(stream=data, filetype="pdf")
        pages_count = doc.page_count
        parts = []
        for i, page in enumerate(doc):
            if i >= MAX_PAGES:
                break
            parts.append(page.get_text("text"))
        text = "\n".join(parts)
        doc.close()
    except Exception:
        try:
            import pdfplumber
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                pages_count = len(pdf.pages)
                text = "\n".join((p.extract_text() or "") for p in pdf.pages[:MAX_PAGES])
        except Exception:
            pass

    if not text.strip():
        warnings.append("El PDF no tiene texto extraíble; parece un escaneado o una imagen.")
    if len(text) > MAX_TEXT_CHARS:
        text = text[:MAX_TEXT_CHARS] + "[…]"
        warnings.append("Texto recortado a 60.000 caracteres.")

    # Secciones por heurística de encabezados
    sections: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in text.splitlines():
        if _looks_like_heading(line):
            current = {
                "id": f"sec-{len(sections)}", "title": line.strip(), "level": 1,
                "text": "", "figureIds": [], "pageStart": None, "pageEnd": None,
            }
            sections.append(current)
        else:
            if current is None:
                current = {"id": "sec-0", "title": "", "level": 0, "text": "", "figureIds": []}
                sections.append(current)
            current["text"] += line.strip() + " "

    for s in sections:
        s["text"] = s["text"].strip()

    return {
        "fileName": file_name, "format": "pdf", "text": text, "sections": sections,
        "figures": [], "warnings": list(dict.fromkeys(warnings)),
        "stats": {"pages": pages_count, "words": count_words(text),
                  "figuresUsed": 0, "figuresDiscarded": 0},
    }


def spreadsheet_to_text(data: bytes) -> str:
    """Convierte XLSX/CSV a texto (para rúbricas)."""
    if not data.startswith(b"PK"):
        return data.decode("utf-8", errors="replace").strip()
    try:
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        out = []
        for ws in wb.worksheets:
            rows = []
            for row in ws.iter_rows(values_only=True):
                cells = ["" if c is None else str(c) for c in row]
                if any(cells):
                    rows.append(",".join(cells))
            if rows:
                out.append(f"# {ws.title}\n" + "\n".join(rows))
        return "\n\n".join(out)
    except Exception:
        return ""


def extract_document(file_name: str, data: bytes, supported: tuple[str, ...] = (".pdf", ".docx", ".md", ".txt")) -> dict[str, Any]:
    ext = "." + file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    if ext in (".md", ".txt"):
        return extract_markdown(file_name, data, ext[1:])
    if ext == ".docx":
        return extract_docx(file_name, data)
    if ext == ".pdf":
        return extract_pdf(file_name, data)
    raise ValueError("Formato no compatible. Usa .pdf, .docx, .md o .txt")


def read_rubric_file(file_name: str, data: bytes) -> str:
    ext = "." + file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    if ext == ".xls":
        raise ValueError("El formato .xls (Excel 97-2003) ya no está soportado. Guarda la rúbrica como .xlsx o .csv.")
    if ext in (".xlsx", ".csv"):
        text = spreadsheet_to_text(data)
        if not text:
            raise ValueError("El archivo no contiene datos.")
        return text
    if ext in (".md", ".txt", ".docx", ".pdf"):
        doc = extract_document(file_name, data)
        if not doc["text"].strip():
            raise ValueError("El archivo no contiene texto extraíble.")
        return doc["text"].strip()
    raise ValueError("Formato no compatible para la rúbrica. Usa .md, .txt, .docx, .pdf, .xlsx o .csv.")
