"""Consola de administración.

Custodiada por un único nombre de usuario + contraseña del entorno
(ADMIN_USERNAME / ADMIN_PASSWORD). El administrador establece la configuración
de tiempo de ejecución aquí — URL y clave de LAMB, y consumer key + secret de
LTI — y lee la URL de lanzamiento LTI para registrar en el LMS.

Los secretos son de escritura sola en el formulario: muestra si cada uno está
configurado, nunca su valor, y un campo en blanco al guardar significa
"mantener sin cambios"."""

import hmac

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .. import config, sessions, settings_store

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def _check_credentials(username: str, password: str) -> bool:
    # Comparación en tiempo constante en ambos campos
    return (
        hmac.compare_digest(username, config.ADMIN_USERNAME)
        and hmac.compare_digest(password, config.ADMIN_PASSWORD)
    )


@router.get("/admin/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "admin_login.html", {"error": None})


@router.post("/admin/login")
async def login(request: Request):
    form = await request.form()
    if not _check_credentials(form.get("username", ""), form.get("password", "")):
        return templates.TemplateResponse(
            request, "admin_login.html", {"error": "Credenciales inválidas."}, status_code=401
        )
    token = sessions.create_admin_session()
    response = RedirectResponse(url="/admin", status_code=303)
    response.set_cookie("admin_session", token, httponly=True, samesite="lax",
                        max_age=config.ADMIN_SESSION_HOURS * 3600)
    return response


@router.post("/admin/logout")
def logout(request: Request):
    token = request.cookies.get("admin_session")
    if token:
        from ..db import delete_admin_session
        delete_admin_session(token)
    response = RedirectResponse(url="/admin/login", status_code=303)
    response.delete_cookie("admin_session")
    return response


@router.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request):
    if not sessions.is_admin(request):
        return RedirectResponse(url="/admin/login", status_code=303)
    return templates.TemplateResponse(request, "admin.html", {
        "settings": settings_store.public_view(),
        "configured": settings_store.is_configured(),
        "lti_launch_url": config.LTI_LAUNCH_URL,
        "saved": request.query_params.get("saved") == "1",
    })


@router.post("/admin/settings")
async def save_settings(request: Request):
    if not sessions.is_admin(request):
        return JSONResponse({"error": "no autorizado"}, status_code=401)
    form = await request.form()

    # Valores no secretos: siempre tomar lo enviado (si está presente).
    for key in ("lamb_api_base", "lti_consumer_key"):
        value = (form.get(key) or "").strip()
        if value:
            settings_store.set_value(key, value)

    # Valores secretos: actualizar solo cuando se proporcione un valor nuevo;
    # un campo en blanco significa "mantener el secreto actual".
    for key in ("lamb_api_key", "lti_secret"):
        value = (form.get(key) or "").strip()
        if value:
            settings_store.set_value(key, value)

    return RedirectResponse(url="/admin?saved=1", status_code=303)
