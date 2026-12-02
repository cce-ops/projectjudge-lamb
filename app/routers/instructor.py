"""Superficies dirigidas al profesorado: configuración de primera apertura,
panel de control (roster + calificación) y devolución de notas al LMS.

La política de calificación en esta plantilla es deliberadamente simple y
conectable:
  - una propuesta opcional de finalización: >= min_turns turnos del estudiante -> 1.0
  - el profesor establece/anula la puntuación final antes de que se envíe
Sustituye propose_completion_score() por una rúbrica, un juez asistente, o
cualquier otra cosa: el flujo aprueba-then-envía se mantiene igual.

En herramientas-ingenieria-lamb, el profesorado también puede calificar
entregas de las tres herramientas de ingeniería desde este panel.
"""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from .. import db, lamb_client, sessions
from ..lti import outcomes

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


def propose_completion_score(user_turns: int, min_turns: int) -> float | None:
    if min_turns <= 0:
        return None
    return 1.0 if user_turns >= min_turns else round(user_turns / min_turns, 2)


@router.get("/setup", response_class=HTMLResponse)
def setup_page(request: Request):
    session = sessions.require_instructor(request)
    try:
        models = lamb_client.list_models()
        error = None
    except Exception as e:  # mostrar problemas de conectividad con LAMB al profesorado
        models, error = [], f"No se pudo alcanzar LAMB: {e}"
    activity = db.get_activity(session["resource_link_id"], session["consumer_guid"])
    return templates.TemplateResponse(request, "setup.html", {
        "session_token": session["token"],
        "models": models,
        "error": error,
        "activity": activity,
    })


@router.post("/setup")
async def setup_save(request: Request):
    session = sessions.require_instructor(request)
    form = await request.form()
    model = form.get("assistant_model", "")
    models = {m["id"]: m["name"] for m in lamb_client.list_models()}
    if model not in models:
        return HTMLResponse("Elige un asistente válido.", status_code=400)

    db.save_activity(
        resource_link_id=session["resource_link_id"],
        consumer_guid=session["consumer_guid"],
        context_id=form.get("context_id", ""),
        context_title=form.get("context_title", ""),
        title=form.get("title") or "Actividad de herramientas de ingeniería",
        assistant_model=model,
        assistant_name=models[model],
        grading_enabled=form.get("grading_enabled") == "on",
        min_turns=int(form.get("min_turns") or 3),
        created_by=session["user_id"],
    )
    return JSONResponse({"ok": True, "redirect": f"/dashboard?session={session['token']}"})


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    session = sessions.require_instructor(request)
    activity = db.get_activity(session["resource_link_id"], session["consumer_guid"])
    rows = db.participants(session["resource_link_id"], session["consumer_guid"])
    min_turns = activity["min_turns"] if activity else 3
    people = []
    for r in rows:
        people.append({
            **{k: r[k] for k in r.keys()},
            "proposed": propose_completion_score(r["user_turns"], min_turns),
        })
    return templates.TemplateResponse(request, "dashboard.html", {
        "session_token": session["token"],
        "activity": activity,
        "people": people,
    })


@router.post("/grades/set")
async def grades_set(request: Request):
    session = sessions.require_instructor(request)
    body = await request.json()
    db.set_grade(
        user_id=int(body["user_id"]),
        resource_link_id=session["resource_link_id"],
        consumer_guid=session["consumer_guid"],
        score=float(body["score"]),
        feedback=body.get("feedback", ""),
        proposed_score=body.get("proposed_score"),
    )
    return JSONResponse({"ok": True})


@router.post("/grades/send")
def grades_send(request: Request):
    """Envía todas las notas aprobadas pero aún no enviadas al LMS vía replaceResult."""
    session = sessions.require_instructor(request)
    rows = db.gradable_rows(session["resource_link_id"], session["consumer_guid"])
    sent, failed = 0, []
    for r in rows:
        result = outcomes.send_grade(
            sourcedid=r["lis_result_sourcedid"],
            outcome_url=r["lis_outcome_service_url"],
            score_0_1=float(r["score"]),
            comment=r["feedback"] or "",
        )
        if result["success"]:
            db.mark_grade_sent(r["user_id"], session["resource_link_id"], session["consumer_guid"])
            sent += 1
        else:
            failed.append({"user_id": r["user_id"], "detail": result["detail"]})
    return JSONResponse({"sent": sent, "failed": failed})
