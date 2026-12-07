import os
import random
import smtplib
import uuid
from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from jose import JWTError, jwt
from passlib.context import CryptContext
from passlib.exc import UnknownHashError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.incident import Incident as RescueRequestModel
from app.models.insurer import InsurerModel
from app.models.user import CustomerModel, GarageModel

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")
pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")

SECRET_KEY = os.getenv("SECRET_KEY", "okoarepair-fixed-secret-key-2026")
ALGORITHM = "HS256"
COOKIE_NAME = "okoa_customer_token"
UPLOAD_DIR = "app/static/uploads/incidents"


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: Optional[str]) -> bool:
    if not hashed:
        return False
    try:
        return pwd_context.verify(plain, hashed)
    except UnknownHashError:
        return plain == hashed


def create_access_token(customer_id: int) -> str:
    expire = datetime.utcnow() + timedelta(days=7)
    return jwt.encode({"sub": str(customer_id), "exp": expire}, SECRET_KEY, algorithm=ALGORITHM)


def get_current_customer(request: Request, db: Session = Depends(get_db)):
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        sub = payload.get("sub")
        if sub is None:
            return None
        customer_id = int(sub)
        return db.query(CustomerModel).filter(CustomerModel.id == customer_id).first()
    except (JWTError, TypeError, ValueError):
        return None


def _attach_auth_cookie(redirect: RedirectResponse, request: Request, token: str) -> RedirectResponse:
    is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    redirect.set_cookie(
        key=COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
        max_age=60 * 60 * 24 * 7,
    )
    return redirect


def _save_file_to_disk(file: Optional[UploadFile], prefix: str) -> Optional[str]:
    if not file or not file.filename:
        return None
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    ext = os.path.splitext(file.filename)[1].lower() or (".mp4" if prefix == "vid" else ".jpg")
    filename = f"{prefix}_{uuid.uuid4().hex}{ext}"
    save_path = os.path.join(UPLOAD_DIR, filename)
    content = file.file.read()
    if not content:
        return None
    with open(save_path, "wb") as f:
        f.write(content)
    return f"/static/uploads/incidents/{filename}"


def _build_accepted_incidents_payload(db: Session, customer_id: int) -> List[Dict[str, Any]]:
    rows = (
        db.query(RescueRequestModel)
        .filter(
            RescueRequestModel.customer_id == customer_id,
            RescueRequestModel.garage_id.isnot(None),
            RescueRequestModel.status.in_(["ACCEPTED", "IN_PROGRESS", "COMPLETED"]),
        )
        .order_by(RescueRequestModel.created_at.desc(), RescueRequestModel.id.desc())
        .all()
    )
    if not rows:
        return []

    garage_ids = {r.garage_id for r in rows if r.garage_id is not None}
    garages_map: Dict[int, GarageModel] = {}
    if garage_ids:
        g_rows = db.query(GarageModel).filter(GarageModel.id.in_(garage_ids)).all()
        garages_map = {g.id: g for g in g_rows}

    payload: List[Dict[str, Any]] = []
    for inc in rows:
        g = garages_map.get(inc.garage_id)
        photo_url = getattr(inc, "photo_url", None) or getattr(inc, "photo_path", None)
        video_url = getattr(inc, "video_url", None) or getattr(inc, "video_path", None)
        media_path = getattr(inc, "media_path", None)
        if not photo_url and not video_url and media_path:
            lowered = str(media_path).lower()
            if lowered.endswith((".mp4", ".mov", ".webm", ".mkv", ".avi")):
                video_url = media_path
            else:
                photo_url = media_path

        payload.append({
            "id": inc.id,
            "garage_id": inc.garage_id,
            "garage_name": (g.garage_name if g else None) or "Garage",
            "garage_phone": (g.phone if g else None) or "",
            "status": inc.status,
            "incident_type": getattr(inc, "incident_type", "Dharura"),
            "problem_description": getattr(inc, "problem_description", "") or "",
            "photo_url": photo_url or "",
            "video_url": video_url or "",
        })
    return payload


def send_reset_code_email(to_email: str, code: str) -> None:
    smtp_host = os.getenv("SMTP_HOST")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER")
    smtp_pass = os.getenv("SMTP_PASS")
    from_email = os.getenv("SMTP_FROM", smtp_user or "no-reply@okoarepair.co.tz")

    if not smtp_host or not smtp_user or not smtp_pass:
        print(f"[OkoaRepair Reset Code] To: {to_email} | Code: {code}")
        return

    msg = EmailMessage()
    msg["Subject"] = "OkoaRepair — Code ya Kubadilisha Nenosiri"
    msg["From"] = from_email
    msg["To"] = to_email
    msg.set_content(
        f"Habari,\n\nCode yako ya kubadilisha nenosiri la OkoaRepair ni: {code}\n"
        f"Code hii itaisha baada ya dakika 10.\n\nOkoaRepair"
    )

    with smtplib.SMTP(smtp_host, smtp_port) as server:
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)


# --- PUBLIC LANDING PAGES ---

@router.get("/", response_class=HTMLResponse)
@router.get("/customer/home", response_class=HTMLResponse)
def customer_home_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="customer/home.html",
        context={},
    )


@router.get("/customer/services", response_class=HTMLResponse)
def customer_services_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="customer/services.html",
        context={},
    )


@router.get("/customer/about", response_class=HTMLResponse)
def customer_about_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="customer/about.html",
        context={},
    )


# --- AUTHENTICATION (REGISTER, LOGIN, LOGOUT, PASSWORD RESET) ---

@router.get("/customer/register", response_class=HTMLResponse)
def register_page(request: Request, next: str = "/customer/report-form"):
    return templates.TemplateResponse(
        request=request,
        name="customer/register.html",
        context={"next_url": next, "error": None},
    )


@router.post("/customer/register", response_class=HTMLResponse)
def register_customer(
    request: Request,
    response: Response,
    full_name: str = Form(...),
    phone: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    next_url: str = Form("/customer/report-form"),
    db: Session = Depends(get_db),
):
    clean_phone = phone.strip()
    clean_email = email.strip().lower()

    existing_email = db.query(CustomerModel).filter(CustomerModel.email == clean_email).first()
    if existing_email:
        return templates.TemplateResponse(
            request=request,
            name="customer/register.html",
            context={
                "next_url": next_url,
                "error": "Barua pepe hiyo imeshatumika. Tafadhali ingia kwenye akaunti yako.",
            },
        )

    customer = CustomerModel(
        full_name=full_name.strip(),
        phone=clean_phone,
        email=clean_email,
        password=hash_password(password),
    )
    db.add(customer)
    db.commit()
    db.refresh(customer)

    token = create_access_token(customer.id)
    target = next_url if next_url and next_url.startswith("/") else "/customer/report-form"
    redirect = RedirectResponse(url=target, status_code=303)
    return _attach_auth_cookie(redirect, request, token)


@router.get("/auth/login", response_class=HTMLResponse)
@router.get("/customer/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/customer/report-form"):
    return templates.TemplateResponse(
        request=request,
        name="auth/login.html",
        context={"next_url": next, "error": None},
    )


@router.post("/auth/login", response_class=HTMLResponse)
@router.post("/customer/login", response_class=HTMLResponse)
def login_customer(
    request: Request,
    phone: str = Form(...),
    password: str = Form(...),
    next_url: str = Form("/customer/report-form"),
    db: Session = Depends(get_db),
):
    identifier = phone.strip()
    lower_id = identifier.lower()

    customer = (
        db.query(CustomerModel)
        .filter((CustomerModel.phone == identifier) | (CustomerModel.email == lower_id))
        .first()
    )

    if customer and verify_password(password, customer.password):
        if not str(customer.password).startswith("$pbkdf2-sha256$"):
            customer.password = hash_password(password)
            db.commit()
        token = create_access_token(customer.id)
        target = next_url if next_url and next_url.startswith("/") else "/customer/report-form"
        redirect = RedirectResponse(url=target, status_code=303)
        return _attach_auth_cookie(redirect, request, token)

    garage = (
        db.query(GarageModel)
        .filter((GarageModel.phone == identifier) | (GarageModel.email == lower_id))
        .first()
    )
    if garage and verify_password(password, getattr(garage, "password", None)):
        linked_customer = (
            db.query(CustomerModel).filter(CustomerModel.email == lower_id).first()
            if getattr(garage, "email", None)
            else None
        )
        if not linked_customer:
            linked_customer = CustomerModel(
                full_name=garage.garage_name or "OkoaRepair User",
                phone=garage.phone or identifier,
                email=(garage.email or f"garage_{garage.id}@okoarepair.local").lower(),
                password=hash_password(password),
            )
            db.add(linked_customer)
            db.commit()
            db.refresh(linked_customer)

        token = create_access_token(linked_customer.id)
        target = next_url if next_url and next_url.startswith("/") else "/customer/report-form"
        redirect = RedirectResponse(url=target, status_code=303)
        return _attach_auth_cookie(redirect, request, token)

    return templates.TemplateResponse(
        request=request,
        name="auth/login.html",
        context={
            "next_url": next_url,
            "error": "Namba ya simu/barua pepe au nenosiri si sahihi.",
        },
    )


@router.post("/customer/logout")
def logout_customer():
    redirect = RedirectResponse(url="/customer/login", status_code=303)
    redirect.delete_cookie(COOKIE_NAME, path="/")
    return redirect


@router.get("/auth/forgot-password", response_class=HTMLResponse)
def forgot_password_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="auth/forgot_password.html",
        context={"email": "", "message": None, "error": None},
    )


@router.post("/auth/forgot-password", response_class=HTMLResponse)
def forgot_password_send_code(
    request: Request,
    email: str = Form(...),
    db: Session = Depends(get_db),
):
    clean_email = email.strip().lower()
    customer = db.query(CustomerModel).filter(CustomerModel.email == clean_email).first()
    if not customer:
        return templates.TemplateResponse(
            request=request,
            name="auth/forgot_password.html",
            context={
                "email": clean_email,
                "message": None,
                "error": "Hakuna akaunti iliyosajiliwa kwa barua pepe hiyo.",
            },
        )

    code = f"{random.randint(100000, 999999)}"
    customer.reset_code = code
    customer.reset_code_expires = datetime.utcnow() + timedelta(minutes=10)
    db.commit()

    send_reset_code_email(clean_email, code)

    return templates.TemplateResponse(
        request=request,
        name="auth/forgot_password.html",
        context={
            "email": clean_email,
            "message": "Code ya uthibitisho imetumwa kwenye barua pepe yako. Ingiza hapa chini pamoja na nenosiri jipya.",
            "error": None,
        },
    )


@router.post("/auth/reset-password", response_class=HTMLResponse)
def reset_password_submit(
    request: Request,
    email: str = Form(...),
    code: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
    db: Session = Depends(get_db),
):
    clean_email = email.strip().lower()
    if new_password != confirm_password:
        return templates.TemplateResponse(
            request=request,
            name="auth/forgot_password.html",
            context={
                "email": clean_email,
                "message": None,
                "error": "Nenosiri jipya na kurudia nenosiri havifanani.",
            },
        )

    customer = db.query(CustomerModel).filter(CustomerModel.email == clean_email).first()
    now = datetime.utcnow()

    if (
        not customer
        or not getattr(customer, "reset_code", None)
        or customer.reset_code != code.strip()
        or not getattr(customer, "reset_code_expires", None)
        or customer.reset_code_expires < now
    ):
        return templates.TemplateResponse(
            request=request,
            name="auth/forgot_password.html",
            context={
                "email": clean_email,
                "message": None,
                "error": "Code si sahihi au muda wake umekwisha. Tuma code nyingine.",
            },
        )

    customer.password = hash_password(new_password)
    customer.reset_code = None
    customer.reset_code_expires = None
    db.commit()

    return RedirectResponse(url="/customer/login", status_code=303)


# --- CUSTOMER REPORT FORM ---

@router.get("/customer/report-form", response_class=HTMLResponse)
def report_form_page(request: Request, db: Session = Depends(get_db)):
    customer = get_current_customer(request, db)
    if not customer:
        return RedirectResponse(url="/customer/login?next=/customer/report-form", status_code=303)

    approved_insurers = (
        db.query(InsurerModel)
        .filter(InsurerModel.status == "APPROVED")
        .order_by(InsurerModel.company_name.asc())
        .all()
    )
    accepted_incidents = _build_accepted_incidents_payload(db, customer.id)
    latest_accepted_id = accepted_incidents[0]["id"] if accepted_incidents else None
    care_phone = os.getenv("CUSTOMER_CARE_PHONE", "+255710681706")

    return templates.TemplateResponse(
        request=request,
        name="customer/report.html",
        context={
            "customer": customer,
            "insurers": approved_insurers,
            "accepted_incidents": accepted_incidents,
            "latest_accepted_id": latest_accepted_id,
            "care_phone": care_phone,
        },
    )


@router.get("/customer/dashboard", response_class=HTMLResponse)
def customer_dashboard_redirect(request: Request, db: Session = Depends(get_db)):
    customer = get_current_customer(request, db)
    if not customer:
        return RedirectResponse(url="/customer/login?next=/customer/report-form", status_code=303)
    return RedirectResponse(url="/customer/report-form", status_code=303)


@router.get("/customer/messages", response_class=HTMLResponse)
def customer_messages_page(
    request: Request,
    incident_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    customer = get_current_customer(request, db)
    if not customer:
        return RedirectResponse(url="/customer/login?next=/customer/messages", status_code=303)

    accepted_incidents = _build_accepted_incidents_payload(db, customer.id)
    initial_id = incident_id or (accepted_incidents[0]["id"] if accepted_incidents else None)

    return templates.TemplateResponse(
        request=request,
        name="customer/messages.html",
        context={
            "customer": customer,
            "accepted_incidents": accepted_incidents,
            "initial_incident_id": initial_id,
        },
    )


# --- GARAGE DISCOVERY, REQUESTS, INSURANCE & STATUS ---

@router.get("/customer/nearby-garages")
def get_nearby_garages(lat: float, lng: float, db: Session = Depends(get_db)):
    garages = db.query(GarageModel).all()
    items = []
    for g in garages:
        lat_val = getattr(g, "latitude", None)
        lng_val = getattr(g, "longitude", None)
        if lat_val is not None and lng_val is not None:
            items.append({
                "id": g.id,
                "name": g.garage_name,
                "phone": g.phone,
                "area": g.location or "Karibu nawe",
                "latitude": float(lat_val),
                "longitude": float(lng_val),
            })
    return {"status": "success", "garages": items}


@router.post("/customer/request-garage")
async def create_rescue_request(
    request: Request,
    garage_id: Optional[int] = Form(None),
    insurer_id: Optional[int] = Form(None),
    policy_number: Optional[str] = Form(None),
    vehicle_plate: Optional[str] = Form(None),
    incident_type: Optional[str] = Form(None),
    problem_description: Optional[str] = Form(None),
    latitude: Optional[float] = Form(None),
    longitude: Optional[float] = Form(None),
    photo: Optional[UploadFile] = File(None),
    video: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    customer = get_current_customer(request, db)
    if not customer:
        raise HTTPException(status_code=401, detail="Tafadhali ingia kwenye akaunti kwanza.")

    content_type = request.headers.get("content-type", "")
    if "application/json" in content_type:
        data = await request.json()
        garage_id = int(data["garage_id"]) if data.get("garage_id") else None
        insurer_id = int(data["insurer_id"]) if data.get("insurer_id") else None
        policy_number = data.get("policy_number")
        vehicle_plate = data.get("vehicle_plate")
        incident_type = data.get("incident_type", "Dharura")
        problem_description = data.get("problem_description", "")
        latitude = float(data["latitude"])
        longitude = float(data["longitude"])

    if latitude is None or longitude is None:
        raise HTTPException(status_code=400, detail="Latitude na Longitude zinahitajika.")

    selected_insurer_id = None
    selected_insurer_name = None
    if insurer_id and int(insurer_id) > 0:
        ins_obj = db.query(InsurerModel).filter(InsurerModel.id == int(insurer_id)).first()
        if ins_obj:
            selected_insurer_id = ins_obj.id
            selected_insurer_name = ins_obj.company_name

    garage_obj = None
    if garage_id and int(garage_id) > 0:
        garage_obj = db.query(GarageModel).filter(GarageModel.id == int(garage_id)).first()

    photo_url = _save_file_to_disk(photo, "img")
    video_url = _save_file_to_disk(video, "vid")

    req_obj = RescueRequestModel(
        customer_id=customer.id,
        garage_id=garage_obj.id if garage_obj else None,
        insurer_id=selected_insurer_id,
        insurer_name=selected_insurer_name,
        policy_number=(policy_number or "").strip().upper() or None,
        vehicle_plate=(vehicle_plate or "").strip().upper() or None,
        incident_type=(incident_type or "Dharura").strip(),
        problem_description=(problem_description or "").strip(),
        latitude=float(latitude),
        longitude=float(longitude),
        photo_path=photo_url,
        media_path=photo_url or video_url,
        video_path=video_url,
        status="PENDING",
    )
    db.add(req_obj)
    db.commit()
    db.refresh(req_obj)

    return {
        "status": "success",
        "request_id": req_obj.id,
        "request_status": req_obj.status,
        "req_status": req_obj.status,
        "garage_name": garage_obj.garage_name if garage_obj else "",
        "garage_phone": garage_obj.phone if garage_obj else "",
        "insurer_name": selected_insurer_name,
        "photo_url": photo_url,
        "video_url": video_url,
    }


@router.post("/customer/submit-insurer-claim")
async def submit_insurer_claim(request: Request, db: Session = Depends(get_db)):
    customer = get_current_customer(request, db)
    if not customer:
        raise HTTPException(status_code=401, detail="Tafadhali ingia kwenye akaunti kwanza.")

    data = await request.json()
    insurer_name_raw = (data.get("insurer_name") or "").strip()
    policy_number = (data.get("policy_number") or "").strip().upper()
    vehicle_info = (data.get("vehicle_info") or "").strip().upper()
    garage_id = int(data["garage_id"]) if data.get("garage_id") else None
    latitude = float(data.get("latitude", -6.7924))
    longitude = float(data.get("longitude", 39.2083))

    if not insurer_name_raw or not policy_number or not vehicle_info:
        raise HTTPException(status_code=400, detail="Jaza taarifa zote za bima na gari.")

    matched_insurer = (
        db.query(InsurerModel)
        .filter(InsurerModel.company_name.ilike(f"%{insurer_name_raw}%"))
        .first()
    )

    latest_inc = (
        db.query(RescueRequestModel)
        .filter(RescueRequestModel.customer_id == customer.id)
        .order_by(RescueRequestModel.created_at.desc(), RescueRequestModel.id.desc())
        .first()
    )

    if latest_inc and not latest_inc.policy_number:
        latest_inc.insurer_id = matched_insurer.id if matched_insurer else None
        latest_inc.insurer_name = matched_insurer.company_name if matched_insurer else insurer_name_raw
        latest_inc.policy_number = policy_number
        latest_inc.vehicle_plate = vehicle_info
        db.commit()
    else:
        new_inc = RescueRequestModel(
            customer_id=customer.id,
            garage_id=garage_id,
            insurer_id=matched_insurer.id if matched_insurer else None,
            insurer_name=matched_insurer.company_name if matched_insurer else insurer_name_raw,
            policy_number=policy_number,
            vehicle_plate=vehicle_info,
            incident_type="Bima / Insurance",
            problem_description=f"Taarifa za bima: {vehicle_info} ({policy_number})",
            latitude=latitude,
            longitude=longitude,
            status="PENDING",
        )
        db.add(new_inc)
        db.commit()

    return {
        "status": "success",
        "matched": bool(matched_insurer),
        "message": (
            f"Taarifa zimeunganishwa na {matched_insurer.company_name}."
            if matched_insurer
            else "Taarifa za bima zimehifadhiwa."
        ),
    }


@router.get("/customer/request-status/{request_id}")
def get_request_status(request_id: int, request: Request, db: Session = Depends(get_db)):
    customer = get_current_customer(request, db)
    if not customer:
        raise HTTPException(status_code=401, detail="Unauthorized")

    req_obj = (
        db.query(RescueRequestModel)
        .filter(RescueRequestModel.id == request_id, RescueRequestModel.customer_id == customer.id)
        .first()
    )
    if not req_obj:
        raise HTTPException(status_code=404, detail="Ombi halijapatikana")

    garage = db.query(GarageModel).filter(GarageModel.id == req_obj.garage_id).first()
    return {
        "status": req_obj.status,
        "request_id": req_obj.id,
        "garage_name": garage.garage_name if garage else "",
        "garage_phone": garage.phone if req_obj.status == "ACCEPTED" and garage else None,
        "connect_url": f"/customer/connect/{req_obj.id}",
    }


@router.get("/customer/connect/{request_id}", response_class=HTMLResponse)
def customer_connect_page(request_id: int, request: Request, db: Session = Depends(get_db)):
    customer = get_current_customer(request, db)
    if not customer:
        return RedirectResponse(url="/customer/login", status_code=303)

    req_obj = (
        db.query(RescueRequestModel)
        .filter(RescueRequestModel.id == request_id, RescueRequestModel.customer_id == customer.id)
        .first()
    )
    if not req_obj or req_obj.status != "ACCEPTED":
        return RedirectResponse(url="/customer/report-form", status_code=303)

    garage = db.query(GarageModel).filter(GarageModel.id == req_obj.garage_id).first()
    return templates.TemplateResponse(
        request=request,
        name="customer/call_chat.html",
        context={
            "role": "customer",
            "rescue_request": req_obj,
            "customer": customer,
            "garage": garage,
            "peer_phone": garage.phone if garage else "",
            "peer_name": garage.garage_name if garage else "Gereji",
        },
    )


@router.post("/customer/upload-media/{request_id}")
async def upload_incident_media(
    request_id: int,
    request: Request,
    media: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    customer = get_current_customer(request, db)
    if not customer:
        raise HTTPException(status_code=401, detail="Unauthorized")

    req_obj = (
        db.query(RescueRequestModel)
        .filter(RescueRequestModel.id == request_id, RescueRequestModel.customer_id == customer.id)
        .first()
    )
    if not req_obj or req_obj.status != "ACCEPTED":
        raise HTTPException(status_code=403, detail="Picha/video hutumwa baada ya gereji kukubali ombi.")

    ext = os.path.splitext(media.filename)[1].lower()
    is_video = ext in {".mp4", ".mov", ".webm", ".mkv", ".avi"}
    saved_url = _save_file_to_disk(media, "vid" if is_video else "img")

    if is_video:
        req_obj.video_path = saved_url
    else:
        req_obj.photo_path = saved_url
    req_obj.media_path = saved_url
    db.commit()

    return {
        "status": "success",
        "media_url": saved_url,
        "photo_url": req_obj.photo_path,
        "video_url": req_obj.video_path,
    }
