import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from jose import JWTError, jwt
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.chat_message import ChatMessage
from app.models.incident import Incident
from app.models.user import CustomerModel, GarageModel
from app.routers.ws_chat import manager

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


def _serialize_incidents(db: Session, incidents: List[Incident]) -> List[Dict[str, Any]]:
    if not incidents:
        return []

    customer_ids = {inc.customer_id for inc in incidents if getattr(inc, "customer_id", None) is not None}
    customers_map: Dict[int, CustomerModel] = {}
    if customer_ids:
        rows = db.query(CustomerModel).filter(CustomerModel.id.in_(customer_ids)).all()
        customers_map = {c.id: c for c in rows}

    serialized: List[Dict[str, Any]] = []
    for inc in incidents:
        cust = customers_map.get(getattr(inc, "customer_id", None))
        registered_name = (
            getattr(cust, "full_name", None)
            or getattr(inc, "customer_name", None)
            or "Mteja"
        )
        customer_phone = (
            getattr(cust, "phone", None)
            or getattr(inc, "customer_phone", None)
            or ""
        )

        photo_url = getattr(inc, "photo_url", None) or getattr(inc, "photo_path", None)
        video_url = getattr(inc, "video_url", None) or getattr(inc, "video_path", None)
        media_path = getattr(inc, "media_path", None)
        if not photo_url and not video_url and media_path:
            lowered = str(media_path).lower()
            if lowered.endswith((".mp4", ".mov", ".webm", ".mkv", ".avi")):
                video_url = media_path
            else:
                photo_url = media_path

        serialized.append({
            "id": inc.id,
            "incident_id": inc.id,
            "customer_id": inc.customer_id,
            "customer_name": registered_name,
            "customer_phone": customer_phone,
            "incident_type": getattr(inc, "incident_type", "Dharura"),
            "problem_description": getattr(inc, "problem_description", ""),
            "requires_towing": bool(getattr(inc, "requires_towing", False)),
            "location_name": getattr(inc, "location_name", None),
            "latitude": getattr(inc, "latitude", None),
            "longitude": getattr(inc, "longitude", None),
            "status": inc.status,
            "photo_url": photo_url,
            "video_url": video_url,
            "created_at": getattr(inc, "created_at", None),
        })

    return serialized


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

    incoming_raw = (
        db.query(Incident)
        .filter(Incident.status == "PENDING", Incident.garage_id.is_(None))
        .order_by(Incident.created_at.desc())
        .all()
    )

    active_raw = (
        db.query(Incident)
        .filter(
            Incident.garage_id == garage.id,
            Incident.status.in_(["ACCEPTED", "IN_PROGRESS"]),
        )
        .order_by(Incident.created_at.desc())
        .all()
    )

    completed_raw = (
        db.query(Incident)
        .filter(
            Incident.garage_id == garage.id,
            Incident.status == "COMPLETED",
        )
        .order_by(Incident.created_at.desc())
        .all()
    )

    incoming_requests = _serialize_incidents(db, incoming_raw)
    active_jobs = _serialize_incidents(db, active_raw)
    completed_jobs = _serialize_incidents(db, completed_raw)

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
    incident = db.query(Incident).filter(Incident.id == incident_id).first()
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
        db.refresh(incident)

        customer = db.query(CustomerModel).filter(CustomerModel.id == incident.customer_id).first()
        customer_name = (
            getattr(customer, "full_name", None)
            or getattr(incident, "customer_name", None)
            or "Mteja"
        )
        customer_phone = (
            getattr(customer, "phone", None)
            or getattr(incident, "customer_phone", None)
            or ""
        )
        photo_url = getattr(incident, "photo_url", None) or getattr(incident, "photo_path", None)
        video_url = getattr(incident, "video_url", None) or getattr(incident, "video_path", None)
        media_path = getattr(incident, "media_path", None)
        if not photo_url and not video_url and media_path:
            if str(media_path).lower().endswith((".mp4", ".mov", ".webm", ".mkv", ".avi")):
                video_url = media_path
            else:
                photo_url = media_path

        existing_first = (
            db.query(ChatMessage)
            .filter(
                ChatMessage.incident_id == incident.id,
                ChatMessage.sender_role == "customer",
            )
            .first()
        )
        if not existing_first:
            att_url = video_url or photo_url
            att_kind = "video" if video_url else ("image" if photo_url else None)
            att_name = os.path.basename(att_url) if att_url else None
            first_msg = ChatMessage(
                room_id=str(incident.id),
                incident_id=incident.id,
                sender_role="customer",
                sender_name=customer_name,
                text=(
                    getattr(incident, "problem_description", None)
                    or getattr(incident, "incident_type", None)
                    or "Ombi la msaada"
                ),
                attachment_url=att_url,
                attachment_kind=att_kind,
                attachment_name=att_name,
                deleted_by_customer=False,
                deleted_by_garage=False,
                created_at=getattr(incident, "created_at", None) or datetime.utcnow(),
            )
            db.add(first_msg)
            db.commit()

        await manager.broadcast_room(
            incident.id,
            {
                "type": "accepted",
                "status": "ACCEPTED",
                "request_id": incident.id,
                "garage_name": garage.garage_name,
                "garage_phone": garage.phone,
                "customer_name": customer_name,
                "video_url": video_url,
                "photo_url": photo_url,
            },
        )
        return {
            "status": "success",
            "message": "Ombi limekubaliwa na kuhamishiwa Kazi Zinazoendelea.",
            "incident_id": incident.id,
            "customer_name": customer_name,
            "customer_phone": customer_phone,
            "video_url": video_url,
            "photo_url": photo_url,
        }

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
    db: Session = Depends(get_db),
    garage: GarageModel = Depends(get_current_garage),
):
    garage.latitude = payload.latitude
    garage.longitude = payload.longitude
    db.commit()
    return {"status": "success", "latitude": payload.latitude, "longitude": payload.longitude}