"""Endpoint de lanzamiento LTI 1.1 — la puerta de entrada.

Todo lo que está aguas arriba de una sesión válida pasa por aquí: validación
de firma, creación de usuario, captura de la tubería de devolución de notas
y enrutamiento de profesor vs estudiante. En un lanzamiento válido se acuña
una sesión y se redirige (303) a la página correcta dentro de la herramienta
con el token de sesión en la URL (fallback seguro para iframes; la cookie
también se establece)."""

import logging

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import config, db, sessions
from ..lti import validation

logger = logging.getLogger("lti")
router = APIRouter()


@router.post("/lti/launch")
async def lti_launch(request: Request):
    form = dict((await request.form()))
    launch_url = f"{config.PUBLIC_BASE_URL}/lti/launch"

    ok, reason = validation.validate_launch(form, launch_url)
    if not ok:
        logger.warning("Lanzamiento LTI rechazado: %s", reason)
        return HTMLResponse(
            "<h1>Lanzamiento rechazado</h1><p>Este lanzamiento no pudo verificarse. "
            "Comprueba la consumer key y el secreto compartido en la configuración de tu LMS.</p>",
            status_code=401,
        )

    consumer_guid = form.get("tool_consumer_instance_guid", "")
    resource_link_id = form.get("resource_link_id", "")
    roles = form.get("roles", "")
    instructor = validation.is_instructor(roles)

    user_id = db.upsert_user(
        lti_user_id=form.get("user_id", ""),
        consumer_guid=consumer_guid,
        username=form.get("ext_user_username") or form.get("lis_person_sourcedid", ""),
        full_name=form.get("lis_person_name_full", ""),
        email=form.get("lis_person_contact_email_primary", ""),
    )

    # Captura la tubería de devolución de notas en el lanzamiento: sourcedid es
    # por usuario y enlace y solo llega en el lanzamiento, así que este es el
    # momento de almacenarlo.
    if not instructor:
        db.upsert_enrollment(
            user_id=user_id,
            resource_link_id=resource_link_id,
            consumer_guid=consumer_guid,
            lis_result_sourcedid=form.get("lis_result_sourcedid", ""),
            lis_outcome_service_url=form.get("lis_outcome_service_url", ""),
        )

    token = sessions.create_session(user_id, resource_link_id, consumer_guid, instructor)

    activity = db.get_activity(resource_link_id, consumer_guid)
    if instructor:
        dest = "/dashboard" if activity else "/setup"
    else:
        # Un estudiante que llega antes de que el profesor configure la
        # actividad obtiene una página de espera amigable, no un error.
        dest = "/tools" if activity else "/waiting"

    response = RedirectResponse(url=f"{dest}?session={token}", status_code=303)
    # SameSite=None para que la cookie sobreviva al iframe del LMS; Secure es
    # requerido con SameSite=None (funciona una vez servido por HTTPS, como es Atenea).
    response.set_cookie(
        "tool_session", token, httponly=True, samesite="none", secure=True,
        max_age=config.SESSION_HOURS * 3600,
    )
    return response
