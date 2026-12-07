import hashlib
import hmac
import os
import random
from datetime import datetime, timedelta
from typing import Dict, Optional, Tuple

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from jose import jwt
from passlib.context import CryptContext
from passlib.exc import UnknownHashError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.insurer import InsurerModel
from app.models.user import CustomerModel, GarageModel

router = APIRouter()

templates = Jinja2Templates(directory="app/templates")

SECRET_KEY = os.getenv("SECRET_KEY", "okoarepair-secret-key-change-in-prod")
ALGORITHM = "HS256"
AUTH_COOKIE_NAME = "okoa_auth_token"
CUSTOMER_COOKIE_NAME = "okoa_customer_token"
PBKDF2_ITERATIONS = 100_000

pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
RESET_CODES: Dict[str, Tuple[str, datetime]] = {}


def hash_password(password: str) -> str:
    salt = os.urandom(16).hex()
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${salt}${dk}"


def verify_password(plain: str, stored_hash: Optional[str]) -> bool:
    if not stored_hash:
        return False
    if stored_hash.startswith("pbkdf2_sha256$"):
        try:
            _, salt, dk = stored_hash.split("$", 2)
            check_dk = hashlib.pbkdf2_hmac(
                "sha256",
                plain.encode("utf-8"),
                salt.encode("utf-8"),
                PBKDF2_ITERATIONS,
            ).hex()
            return hmac.compare_digest(dk, check_dk)
        except ValueError:
            return False
    try:
        return pwd_context.verify(plain, stored_hash)
    except UnknownHashError:
        return hmac.compare_digest(plain, stored_hash)


def _parse_coord(value: Optional[str]) -> Optional[float]:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def find_account_by_identifier(db: Session, identifier: str) -> Optional[Tuple[object, str]]:
    cleaned = (identifier or "").strip()
    if not cleaned:
        return None

    lowered = cleaned.lower()
    uppered = cleaned.upper()

    garage = (
        db.query(GarageModel)
        .filter(
            (GarageModel.email == lowered)
            | (GarageModel.garage_id == uppered)
            | (GarageModel.phone == cleaned)
        )
        .first()
    )
    if garage:
        return garage, "garage"

    insurer = (
        db.query(InsurerModel)
        .filter(
            (InsurerModel.email == lowered)
            | (InsurerModel.insurer_code == uppered)
            | (InsurerModel.phone == cleaned)
        )
        .first()
    )
    if insurer:
        return insurer, "insurer"

    customer = (
        db.query(CustomerModel)
        .filter((CustomerModel.email == lowered) | (CustomerModel.phone == cleaned))
        .first()
    )
    if customer:
        return customer, "customer"

    return None


def create_access_token(user_id: int, role: str) -> str:
    expire = datetime.utcnow() + timedelta(days=7)
    return jwt.encode(
        {"sub": str(user_id), "role": role, "exp": expire},
        SECRET_KEY,
        algorithm=ALGORITHM,
    )


def _set_session_cookies(response: RedirectResponse, request: Request, user_id: int, role: str) -> RedirectResponse:
    is_https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    token = create_access_token(user_id, role)
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
        max_age=60 * 60 * 24 * 7,
    )
    if role == "customer":
        response.set_cookie(
            key=CUSTOMER_COOKIE_NAME,
            value=token,
            httponly=True,
            samesite="lax",
            secure=is_https,
            path="/",
            max_age=60 * 60 * 24 * 7,
        )
    return response


@router.get("/auth/login", response_class=HTMLResponse)
async def login_page(request: Request, next: str = "/customer/report-form", error: Optional[str] = None):
    return templates.TemplateResponse(
        request=request,
        name="auth/login.html",
        context={"next_url": next, "error": error},
    )


@router.get("/garage/register", response_class=HTMLResponse)
async def garage_register_page(request: Request, error: Optional[str] = None):
    return templates.TemplateResponse(
        request=request,
        name="garage/register.html",
        context={"error": error},
    )


@router.get("/insurer/register", response_class=HTMLResponse)
async def insurer_register_page(request: Request, error: Optional[str] = None):
    return templates.TemplateResponse(
        request=request,
        name="insurer/register.html",
        context={"error": error},
    )


@router.post("/auth/login", response_class=HTMLResponse)
async def login_process(
    request: Request,
    identifier: str = Form(...),
    password: str = Form(...),
    next_url: str = Form("/customer/report-form"),
    db: Session = Depends(get_db),
):
    found = find_account_by_identifier(db, identifier)
    if not found:
        return templates.TemplateResponse(
            request=request,
            name="auth/login.html",
            context={
                "next_url": next_url,
                "error": "Akaunti haikupatikana. Hakiki Email, ID/Code, au Namba ya Simu.",
            },
        )

    account, role = found
    if not verify_password(password, account.password):
        return templates.TemplateResponse(
            request=request,
            name="auth/login.html",
            context={"next_url": next_url, "error": "Nenosiri si sahihi."},
        )

    if role == "garage" and getattr(account, "status", "APPROVED") != "APPROVED":
        return templates.TemplateResponse(
            request=request,
            name="auth/login.html",
            context={"next_url": next_url, "error": "Akaunti ya gereji bado haijaidhinishwa na Admin."},
        )

    if role == "insurer" and getattr(account, "status", "PENDING") != "APPROVED":
        return templates.TemplateResponse(
            request=request,
            name="auth/login.html",
            context={
                "next_url": next_url,
                "error": f"Akaunti ya kampuni ya bima ({account.insurer_code}) bado ipo PENDING. Subiri Admin aithibitishe.",
            },
        )

    if role == "garage":
        target_url = "/garage/dashboard"
    elif role == "insurer":
        target_url = "/insurer/dashboard"
    elif role == "admin":
        target_url = "/admin/dashboard"
    else:
        target_url = next_url if next_url and next_url.startswith("/") else "/customer/report-form"

    redirect = RedirectResponse(url=target_url, status_code=303)
    return _set_session_cookies(redirect, request, account.id, role)


@router.post("/auth/send-reset-code")
async def send_reset_code(email: str = Form(...), db: Session = Depends(get_db)):
    clean_email = (email or "").strip().lower()
    found = find_account_by_identifier(db, clean_email)
    if not found:
        return JSONResponse(
            status_code=404,
            content={"detail": "Hakuna akaunti iliyosajiliwa kwa barua pepe hiyo."},
        )

    code = f"{random.randint(100000, 999999)}"
    RESET_CODES[clean_email] = (code, datetime.utcnow() + timedelta(minutes=15))
    print(f"[RESET CODE] Email: {clean_email} | Code: {code}")
    return {"status": "success", "message": "Code imetumwa.", "code_preview": code}


@router.post("/auth/reset-password")
async def reset_password_process(
    email: str = Form(...),
    code: str = Form(...),
    new_password: str = Form(...),
    confirm_password: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    clean_email = (email or "").strip().lower()
    found = find_account_by_identifier(db, clean_email)
    if not found:
        raise HTTPException(status_code=404, detail="Hakuna akaunti iliyosajiliwa kwa barua pepe hiyo.")

    if confirm_password is not None and new_password != confirm_password:
        raise HTTPException(status_code=400, detail="Manenosiri mapya hayafanani.")

    saved = RESET_CODES.get(clean_email)
    if not saved or saved[0] != (code or "").strip() or datetime.utcnow() > saved[1]:
        raise HTTPException(status_code=400, detail="Code si sahihi au imeisha muda wake.")

    account, _ = found
    account.password = hash_password(new_password)
    db.commit()
    RESET_CODES.pop(clean_email, None)

    return {"status": "success", "message": "Nenosiri limesasishwa kikamilifu."}


@router.post("/garage/register-process")
async def garage_register_process(
    request: Request,
    garage_name: str = Form(...),
    owner_name: str = Form(...),
    email: str = Form(...),
    phone: str = Form(...),
    location: str = Form(...),
    password: str = Form(...),
    latitude: Optional[str] = Form(None),
    longitude: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    try:
        clean_email = email.strip().lower()
        clean_phone = phone.strip()

        existing_garage = (
            db.query(GarageModel)
            .filter((GarageModel.email == clean_email) | (GarageModel.phone == clean_phone))
            .first()
        )

        if existing_garage:
            return templates.TemplateResponse(
                request=request,
                name="garage/register.html",
                context={"error": "Gereji yenye Email au Namba ya Simu hii tayari ipo kwenye mfumo!"},
            )

        while True:
            random_num = random.randint(1000, 9999)
            generated_garage_id = f"GARAGE-DSM-{random_num}"
            if not db.query(GarageModel).filter(GarageModel.garage_id == generated_garage_id).first():
                break

        lat_val = _parse_coord(latitude)
        lng_val = _parse_coord(longitude)
        hashed_pwd = hash_password(password)

        new_garage = GarageModel(
            garage_id=generated_garage_id,
            garage_name=garage_name.strip(),
            email=clean_email,
            phone=clean_phone,
            location=location.strip(),
            latitude=lat_val,
            longitude=lng_val,
            password=hashed_pwd,
            status="APPROVED",
        )

        db.add(new_garage)
        db.commit()
        db.refresh(new_garage)

        success_msg = (
            f"Usajili umefanikiwa! Garage ID yako ni: {generated_garage_id}. "
            f"Tumia ID hii na nenosiri lako kulogin."
        )

        return RedirectResponse(
            url=f"/auth/login?error={success_msg}",
            status_code=303,
        )

    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Hitilafu wakati wa kuhifadhi: {str(e)}")


@router.post("/insurer/register-process", response_class=HTMLResponse)
async def insurer_register_process(
    request: Request,
    company_name: str = Form(...),
    email: str = Form(...),
    phone: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    try:
        clean_email = email.strip().lower()
        clean_phone = phone.strip()

        existing = (
            db.query(InsurerModel)
            .filter((InsurerModel.email == clean_email) | (InsurerModel.phone == clean_phone))
            .first()
        )
        if existing:
            return templates.TemplateResponse(
                request=request,
                name="insurer/register.html",
                context={"error": "Kampuni ya bima yenye Email au Namba ya Simu hii tayari imesajiliwa!"},
            )

        while True:
            code = f"INS-{random.randint(1000, 9999)}"
            if not db.query(InsurerModel).filter(InsurerModel.insurer_code == code).first():
                break

        new_insurer = InsurerModel(
            insurer_code=code,
            company_name=company_name.strip(),
            email=clean_email,
            phone=clean_phone,
            password=hash_password(password),
            status="PENDING",
        )
        db.add(new_insurer)
        db.commit()
        db.refresh(new_insurer)

        success_msg = (
            f"Usajili wa {new_insurer.company_name} umepokelewa! Insurer Code yako ni {new_insurer.insurer_code}. "
            f"Akaunti ipo PENDING ikisubiri uthibitisho wa Admin."
        )

        return templates.TemplateResponse(
            request=request,
            name="insurer/register.html",
            context={"success": success_msg},
        )
    except Exception as e:
        db.rollback()
        return templates.TemplateResponse(
            request=request,
            name="insurer/register.html",
            context={"error": f"Hitilafu wakati wa kusajili kampuni ya bima: {str(e)}"},
        )
