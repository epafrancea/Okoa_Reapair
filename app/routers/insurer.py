import os
from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.incident import Incident
from app.models.insurer import InsurerModel
from app.models.user import GarageModel

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

SECRET_KEY = os.getenv("SECRET_KEY", "okoarepair-secret-key-change-in-prod")
ALGORITHM = "HS256"
AUTH_COOKIE_NAME = "okoa_auth_token"


def _get_current_insurer(request: Request, db: Session):
    token = request.cookies.get(AUTH_COOKIE_NAME)
    if not token:
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        role = payload.get("role")
        user_id = payload.get("sub")
        if role != "insurer" or not user_id:
            return None
        insurer = db.query(InsurerModel).filter(InsurerModel.id == int(user_id)).first()
        return insurer
    except (JWTError, ValueError, TypeError):
        return None


@router.get("/insurer/dashboard", response_class=HTMLResponse)
async def insurer_dashboard(request: Request, db: Session = Depends(get_db)):
    insurer = _get_current_insurer(request, db)
    if not insurer:
        return RedirectResponse(url="/auth/login", status_code=303)

    incidents = (
        db.query(Incident)
        .filter(
            (Incident.insurer_id == insurer.id)
            | (Incident.insurer_name.ilike(insurer.company_name))
        )
        .order_by(Incident.created_at.desc())
        .all()
    )

    garages = db.query(GarageModel).all()
    garage_map = {g.id: g for g in garages}

    enriched_incidents = []
    pending_count = 0
    active_count = 0
    completed_count = 0
    towing_count = 0

    for inc in incidents:
        status_upper = (inc.status or "PENDING").upper()
        if status_upper == "PENDING":
            pending_count += 1
        elif status_upper in ("ACCEPTED", "IN_PROGRESS"):
            active_count += 1
        elif status_upper == "COMPLETED":
            completed_count += 1

        if inc.requires_towing:
            towing_count += 1

        assigned_garage = garage_map.get(inc.garage_id)
        enriched_incidents.append(
            {
                "incident_id": inc.incident_id,
                "policy_number": inc.policy_number or "-",
                "vehicle_plate": inc.vehicle_plate or "-",
                "incident_type": inc.incident_type or "-",
                "requires_towing": bool(inc.requires_towing),
                "latitude": inc.latitude,
                "longitude": inc.longitude,
                "photo_path": inc.photo_path,
                "status": status_upper,
                "garage_name": assigned_garage.garage_name if assigned_garage else "Haijapangiwa",
                "garage_code": assigned_garage.garage_id if assigned_garage else "-",
                "created_at": inc.created_at.strftime("%Y-%m-%d %H:%M") if inc.created_at else "-",
            }
        )

    total_count = len(enriched_incidents)
    sla_rate = round((completed_count / total_count) * 100, 1) if total_count > 0 else 0.0

    return templates.TemplateResponse(
        request=request,
        name="insurer/dashboard.html",
        context={
            "insurer": insurer,
            "incidents": enriched_incidents,
            "garages": garages,
            "total_count": total_count,
            "pending_count": pending_count,
            "active_count": active_count,
            "completed_count": completed_count,
            "towing_count": towing_count,
            "sla_rate": sla_rate,
        },
    )