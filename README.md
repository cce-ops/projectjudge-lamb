# ProjectJudge (LAMB)

Migración de `cce-ops/ProjectJudge` (React/TypeScript + Cloudflare Pages) a la
plantilla `lamb-tool-template`: **Python 3.12 + FastAPI + Jinja2 + SQLite + LTI 1.1**.

Herramienta de apoyo al profesorado para evaluar informes de ingeniería con IA.
**No emite nota global** (solo valoración cualitativa: Correcto / Mejorable / Insuficiente).

## Funcionalidad (flujo de 3 pasos)

1. **Rúbrica** — pegar o adjuntar (.md/.txt/.docx/.pdf/.xlsx/.csv), interpretar con IA, revisar criterios y confirmar.
2. **Informe** — subir informe (.pdf/.docx/.md/.txt), hasta 2 referencias, resumen de extracción y estimación de llamadas/tokens.
3. **Resultados** — valoración global, ficha, evaluación por apartados, apartados ausentes/no evaluados, comprobaciones mecánicas, próximos pasos y coherencia. Descarga Markdown y Word.

## Módulos

| Archivo | Qué contiene |
|---------|--------------|
| `app/tools/extract.py` | Extracción PDF/DOCX/MD/TXT y hojas de cálculo para rúbricas |
| `app/tools/ai.py` | Cliente Gemini JSON con 5 intentos, backoff 2-4-8-16 s y cadena de 5 modelos con fallback |
| `app/tools/evaluate.py` | Parseo de rúbrica, mapa de apartados, evaluación por secciones (20 máx.), síntesis y orquestación |
| `app/tools/sections.py` | Plantilla de 13 apartados de ingeniería, heurística de títulos, checks mecánicos y fusión de secciones pequeñas |
| `app/tools/report.py` | Generación de Markdown y DOCX (Office Open XML mínimo, sin dependencias) |
| `app/routers/tools.py` | Rutas `/demo/*` (pruebas sin LMS) y `/tools/*` (producción LTI) |

## Límites (iguales al original)

- 20 secciones máximas por informe, 6000 chars/sección, 60.000 chars de texto.
- Hasta 2 informes de referencia (solo sus nombres llegan a la síntesis, como en el original).
- 3 minutos de timeout por llamada; circuit breaker a 3 fallos consecutivos.
- Sin OCR: los PDF escaneados se avisan y no se evalúan.

## Puesta en marcha

```bash
cp .env.example .env   # ADMIN_USERNAME, ADMIN_PASSWORD, PUBLIC_BASE_URL
set -a; . .env; set +a
uvicorn app.main:app --host 127.0.0.1 --port 8080
```

Prueba sin LMS: `http://localhost:8080/demo/projectjudge`.

> Nota: la evaluación real necesita una API key de Gemini y hace llamadas a Internet. Sin key se puede usar la interfaz pero no interpretar rúbricas ni evaluar.

## Dependencias para PDF

Para extraer mejor los PDF instala `pymupdf` (recomendado) o `pdfplumber`:

```bash
pip install pymupdf
```

## Licencia

GPL-3.0 (plantilla LAMB).
