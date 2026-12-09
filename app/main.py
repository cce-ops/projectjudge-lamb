"""herramientas-ingenieria-lamb — tool educativo conectado a LAMB por LTI 1.1.

Punto de entrada FastAPI. Monta:
  - LTI launch + validación OAuth
  - Chat de estudiante (streaming desde LAMB)
  - Setup y dashboard de profesorado (roster, notas, passback al LMS)
  - Consola de administración (/admin)
  - Las tres herramientas de ingeniería (viabilidad, planificador, diseño)

Arranque:
    uvicorn app.main:app --host 0.0.0.0 --port 8080
"""

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import db, settings_store
from .routers import admin, api, chat, instructor, lti_launch, tools

app = FastAPI(title="Herramientas de Ingeniería (LAMB)", docs_url=None, redoc_url=None)


@app.on_event("startup")
def _startup() -> None:
    db.init_db()
    settings_store.seed_from_env()


@app.get("/healthz")
def healthz() -> JSONResponse:
    return JSONResponse({"status": "ok"})


app.include_router(admin.router)
app.include_router(lti_launch.router)
app.include_router(chat.router)
app.include_router(instructor.router)
app.include_router(tools.router)
app.include_router(api.router)

app.mount("/static", StaticFiles(directory="app/static"), name="static")

templates = Jinja2Templates(directory="app/templates")
