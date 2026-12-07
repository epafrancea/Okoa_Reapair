import hmac
import os
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from jose import JWTError, jwt
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.incident import Incident
from app.models.insurer import InsurerModel
from app.models.user import CustomerModel, GarageModel

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")

SECRET_KEY = os.getenv("SECRET_KEY", "okoarepair-secret-key-change-in-prod")
ALGORITHM = "HS256"
AUTH_COOKIE_NAME = "okoa_auth_token"

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@okoarepair.co.tz").strip().lower()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "OkoaAdmin@2026")


class StatusUpdatePayload(BaseModel):
    status: str


class IncidentManagePayload(BaseModel):
    garage_id: Optional[int] = None
    status: Optional[str] = None


def _create_admin_token() -> str:
    expire = datetime.utcnow() + timedelta(days=7)
    return jwt.encode(
        {"sub": "0", "role": "admin", "email": ADMIN_EMAIL, "exp": expire},
        SECRET_KEY,
        algorithm=ALGORITHM,
    )


def _is_admin_authenticated(request: Request) -> bool:
    token = request.cookies.get(AUTH_COOKIE_NAME)
    if not token:
        return False
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload.get("role") == "admin"
    except JWTError:
        return False


def _require_admin(request: Request):
    if not _is_admin_authenticated(request):
        raise HTTPException(status_code=403, detail="Ruhusa ya Admin pekee inahitajika.")


@router.get("/admin", response_class=HTMLResponse)
async def admin_root():
    return RedirectResponse(url="/admin/dashboard", status_code=307)


@router.get("/admin/login", response_class=HTMLResponse)
async def admin_login_page(request: Request, error: Optional[str] = None):
    if _is_admin_authenticated(request):
        return RedirectResponse(url="/admin/dashboard", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="admin/login.html",
        context={"error": error, "admin_email_hint": ADMIN_EMAIL},
    )


@router.post("/admin/login", response_class=HTMLResponse)
async def admin_login_process(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
):
    clean_email = (email or "").strip().lower()
    email_ok = hmac.compare_digest(clean_email, ADMIN_EMAIL)
    pass_ok = hmac.compare_digest(password or "", ADMIN_PASSWORD)

    if not (email_ok and pass_ok):
        return templates.TemplateResponse(
            request=request,
            name="admin/login.html",
            context={
                "error": "Email au Password maalum ya Admin si sahihi.",
                "admin_email_hint": ADMIN_EMAIL,
            },
        )

    redirect = RedirectResponse(url="/admin/dashboard", status_code=303)
    redirect.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=_create_admin_token(),
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 7,
    )
    return redirect


@router.get("/admin/logout")
async def admin_logout():
    redirect = RedirectResponse(url="/admin/login", status_code=303)
    redirect.delete_cookie(AUTH_COOKIE_NAME)
    return redirect


@router.get("/admin/dashboard", response_class=HTMLResponse)
async def admin_dashboard(request: Request, db: Session = Depends(get_db)):
    if not _is_admin_authenticated(request):
        return RedirectResponse(url="/admin/login", status_code=303)

    insurers = db.query(InsurerModel).order_by(InsurerModel.created_at.desc()).all()
    garages = db.query(GarageModel).order_by(GarageModel.id.desc()).all()
    customers = db.query(CustomerModel).order_by(CustomerModel.id.desc()).all()
    incidents = db.query(Incident).order_by(Incident.created_at.desc()).all()

    garage_map = {g.id: g for g in garages}
    insurer_map = {i.id: i for i in insurers}

    enriched_incidents = []
    pending_inc = 0
    active_inc = 0
    completed_inc = 0
    towing_inc = 0

    for inc in incidents:
        st = (inc.status or "PENDING").upper()
        if st == "PENDING":
            pending_inc += 1
        elif st in ("ACCEPTED", "IN_PROGRESS"):
            active_inc += 1
        elif st == "COMPLETED":
            completed_inc += 1

        if inc.requires_towing:
            towing_inc += 1

        g_obj = garage_map.get(inc.garage_id)
        i_obj = insurer_map.get(inc.insurer_id)
        enriched_incidents.append(
            {
                "incident_id": inc.incident_id,
                "customer_id": inc.customer_id,
                "garage_id": inc.garage_id,
                "garage_name": g_obj.garage_name if g_obj else "Haijapangiwa",
                "insurer_name": i_obj.company_name if i_obj else (inc.insurer_name or "Binafsi / Hakuna"),
                "policy_number": inc.policy_number or "-",
                "vehicle_plate": inc.vehicle_plate or "-",
                "incident_type": inc.incident_type or "-",
                "requires_towing": bool(inc.requires_towing),
                "latitude": inc.latitude,
                "longitude": inc.longitude,
                "status": st,
                "created_at": inc.created_at.strftime("%Y-%m-%d %H:%M") if inc.created_at else "-",
            }
        )

    pending_insurers = sum(1 for i in insurers if (i.status or "PENDING").upper() == "PENDING")
    approved_insurers = sum(1 for i in insurers if (i.status or "").upper() == "APPROVED")
    approved_garages = sum(1 for g in garages if (g.status or "").upper() == "APPROVED")
    total_inc = len(enriched_incidents)
    sla_rate = round((completed_inc / total_inc) * 100, 1) if total_inc > 0 else 0.0

    return templates.TemplateResponse(
        request=request,
        name="admin/dashboard.html",
        context={
            "admin_email": ADMIN_EMAIL,
            "insurers": insurers,
            "garages": garages,
            "customers": customers,
            "incidents": enriched_incidents,
            "stats": {
                "total_incidents": total_inc,
                "pending_incidents": pending_inc,
                "active_incidents": active_inc,
                "completed_incidents": completed_inc,
                "towing_incidents": towing_inc,
                "sla_rate": sla_rate,
                "total_insurers": len(insurers),
                "pending_insurers": pending_insurers,
                "approved_insurers": approved_insurers,
                "total_garages": len(garages),
                "approved_garages": approved_garages,
                "total_customers": len(customers),
            },
        },
    )


@router.post("/admin/insurers/{insurer_id}/status")
async def update_insurer_status(
    insurer_id: int,
    payload: StatusUpdatePayload,
    request: Request,
    db: Session = Depends(get_db),
):
    _require_admin(request)
    insurer = db.query(InsurerModel).filter(InsurerModel.id == insurer_id).first()
    if not insurer:
        raise HTTPException(status_code=404, detail="Kampuni ya bima haikupatikana.")

    new_status = payload.status.strip().upper()
    if new_status not in ("APPROVED", "PENDING", "SUSPENDED"):
        raise HTTPException(status_code=400, detail="Status batili.")

    insurer.status = new_status
    db.commit()
    return {
        "status": "success",
        "message": f"Kampuni {insurer.company_name} sasa ipo {new_status}.",
    }


@router.post("/admin/garages/{garage_id}/status")
async def update_garage_status(
    garage_id: int,
    payload: StatusUpdatePayload,
    request: Request,
    db: Session = Depends(get_db),
):
    _require_admin(request)
    garage = db.query(GarageModel).filter(GarageModel.id == garage_id).first()
    if not garage:
        raise HTTPException(status_code=404, detail="Gereji haikupatikana.")

    new_status = payload.status.strip().upper()
    if new_status not in ("APPROVED", "PENDING", "SUSPENDED"):
        raise HTTPException(status_code=400, detail="Status batili.")

    garage.status = new_status
    db.commit()
    return {
        "status": "success",
        "message": f"Gereji {garage.garage_name} sasa ipo {new_status}.",
    }


@router.post("/admin/incidents/{incident_id}/manage")
async def manage_incident(
    incident_id: int,
    payload: IncidentManagePayload,
    request: Request,
    db: Session = Depends(get_db),
):
    _require_admin(request)
    inc = db.query(Incident).filter(Incident.incident_id == incident_id).first()
    if not inc:
        raise HTTPException(status_code=404, detail="Tukio halikupatikana.")

    if payload.garage_id is not None:
        if payload.garage_id == 0:
            inc.garage_id = None
        else:
            garage = db.query(GarageModel).filter(GarageModel.id == payload.garage_id).first()
            if not garage:
                raise HTTPException(status_code=404, detail="Gereji iliyochaguliwa haipo.")
            inc.garage_id = garage.id
            if (inc.status or "PENDING").upper() == "PENDING" and not payload.status:
                inc.status = "ACCEPTED"

    if payload.status:
        st = payload.status.strip().upper()
        if st not in ("PENDING", "ACCEPTED", "IN_PROGRESS", "COMPLETED", "CANCELLED"):
            raise HTTPException(status_code=400, detail="Status ya tukio si sahihi.")
        inc.status = st

    db.commit()
    return {"status": "success", "message": f"Tukio INC-{incident_id} limesasishwa."}