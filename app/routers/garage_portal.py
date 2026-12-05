from datetime import datetime
from typing import Optional
import os
from fastapi import APIRouter, Cookie, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from jose import JWTError, jwt
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.incident import Incident
from app.models.user import GarageModel

router = APIRouter(prefix="/garage", tags=["Garage Portal"])
templates = Jinja2Templates(directory="app/templates")


SECRET_KEY = os.getenv("SECRET_KEY", "okoarepair-secret-key-change-in-prod")
ALGORITHM = "HS256"
AUTH_COOKIE_NAME = "okoa_auth_token"


class JobActionPayload(BaseModel):
    action: str  # ACCEPT, REJECT, START, COMPLETE


class LiveLocationPayload(BaseModel):
    latitude: float
    longitude: float


def get_current_garage(
    db: Session = Depends(get_db),
    okoa_auth_token: Optional[str] = Cookie(default=None),
) -> GarageModel:
    if not okoa_auth_token:
        raise HTTPException(status_code=401, detail="Tafadhali ingia kwanza.")
    try:
        payload = jwt.decode(okoa_auth_token, SECRET_KEY, algorithms=[ALGORITHM])
        role = payload.get("role")
        sub = payload.get("sub")
        if role != "garage" or not sub:
            raise HTTPException(status_code=403, detail="Huna ruhusa ya kufikia portal ya gereji.")
        garage = db.query(GarageModel).filter(GarageModel.id == int(sub)).first()
        if not garage:
            raise HTTPException(status_code=404, detail="Gereji haikupatikana.")
        return garage
    except (JWTError, ValueError):
        raise HTTPException(status_code=401, detail="Session imeisha, tafadhali ingia tena.")


@router.get("/dashboard", response_class=HTMLResponse)
async def garage_dashboard(
    request: Request,
    db: Session = Depends(get_db),
    okoa_auth_token: Optional[str] = Cookie(default=None),
):
    garage: Optional[GarageModel] = None
    if okoa_auth_token:
        try:
            payload = jwt.decode(okoa_auth_token, SECRET_KEY, algorithms=[ALGORITHM])
            if payload.get("role") == "garage" and payload.get("sub"):
                garage = db.query(GarageModel).filter(GarageModel.id == int(payload["sub"])).first()
        except (JWTError, ValueError):
            garage = None

    if not garage:
        return RedirectResponse(url="/auth/login?error=Tafadhali ingia kama gereji.", status_code=303)

    # 1. Maombi mapya (PENDING na bado hayajachukuliwa na gereji)
    incoming_requests = (
        db.query(Incident)
        .filter(Incident.status == "PENDING", Incident.garage_id.is_(None))
        .order_by(Incident.created_at.desc())
        .all()
    )

    # 2. Kazi zinazoendelea za gereji hii pekee
    active_jobs = (
        db.query(Incident)
        .filter(
            Incident.garage_id == garage.id,
            Incident.status.in_(["ACCEPTED", "IN_PROGRESS"]),
        )
        .order_by(Incident.created_at.desc())
        .all()
    )

    # 3. Historia ya kazi zilizokamilika za gereji hii pekee
    completed_jobs = (
        db.query(Incident)
        .filter(
            Incident.garage_id == garage.id,
            Incident.status == "COMPLETED",
        )
        .order_by(Incident.created_at.desc())
        .all()
    )

    total_handled = len(active_jobs) + len(completed_jobs)
    completion_rate = round((len(completed_jobs) / total_handled) * 100, 1) if total_handled > 0 else 0.0

    return templates.TemplateResponse(
        request=request,
        name="garage/dashboard.html",
        context={
            "garage": garage,
            "incoming_requests": incoming_requests,
            "active_jobs": active_jobs,
            "completed_jobs": completed_jobs,
            "completion_rate": completion_rate,
            "now": datetime.utcnow(),
        },
    )


@router.post("/requests/{incident_id}/respond")
async def respond_to_request(
    incident_id: int,
    payload: JobActionPayload,
    db: Session = Depends(get_db),
    garage: GarageModel = Depends(get_current_garage),
):
    incident = db.query(Incident).filter(Incident.incident_id == incident_id).first()
    if not incident:
        raise HTTPException(status_code=404, detail="Ombi halikupatikana.")

    action = payload.action.upper().strip()

    if action == "ACCEPT":
        if incident.status != "PENDING" or (incident.garage_id is not None and incident.garage_id != garage.id):
            return JSONResponse(
                status_code=409,
                content={"detail": "Ombi hili limeshachukuliwa na gereji nyingine au halipo tena PENDING."},
            )
        incident.garage_id = garage.id
        incident.status = "ACCEPTED"
        db.commit()
        return {"status": "success", "message": "Ombi limekubaliwa na kuhamishiwa Kazi Zinazoendelea."}

    if action == "REJECT":
        return {"status": "success", "message": "Ombi limekataliwa kwa gereji yako."}

    if action == "START":
        if incident.garage_id != garage.id:
            raise HTTPException(status_code=403, detail="Kazi hii si ya gereji yako.")
        incident.status = "IN_PROGRESS"
        db.commit()
        return {"status": "success", "message": "Kazi imeanza (IN_PROGRESS)."}

    if action == "COMPLETE":
        if incident.garage_id != garage.id:
            raise HTTPException(status_code=403, detail="Kazi hii si ya gereji yako.")
        incident.status = "COMPLETED"
        db.commit()
        return {"status": "success", "message": "Kazi imekamilika (COMPLETED)."}

    raise HTTPException(status_code=400, detail="Action isiyotambulika.")


@router.post("/update-location")
async def update_live_location(
    payload: LiveLocationPayload,
    garage: GarageModel = Depends(get_current_garage),
):
    print(f"[LIVE GPS] Garage {garage.garage_id} ({garage.garage_name}) -> ({payload.latitude}, {payload.longitude})")
    return {"status": "success", "latitude": payload.latitude, "longitude": payload.longitude}
