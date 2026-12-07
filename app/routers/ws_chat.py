from datetime import datetime, timezone
import json
import os
import shutil
import uuid
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from jose import JWTError, jwt
from sqlalchemy import text
from sqlalchemy.orm import Session

try:
    from app.config import settings
    SECRET_KEY = settings.SECRET_KEY
    ALGORITHM = settings.ALGORITHM
except ImportError:
    try:
        from app.core.config import settings
        SECRET_KEY = settings.SECRET_KEY
        ALGORITHM = settings.ALGORITHM
    except ImportError:
        SECRET_KEY = os.getenv("SECRET_KEY", "okoarepair-secret-key")
        ALGORITHM = os.getenv("ALGORITHM", "HS256")

from app.database import SessionLocal, get_db

try:
    from app.models.incident_models import IncidentRequest
except ImportError:
    IncidentRequest = None

router = APIRouter(tags=["Chat & WebSockets"])

UPLOAD_DIR = os.path.join("app", "static", "uploads", "chat")
os.makedirs(UPLOAD_DIR, exist_ok=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_dt(val) -> Optional[datetime]:
    if not val:
        return None
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _ensure_chat_tables(db: Session) -> None:
    db.execute(text("""
        CREATE TABLE IF NOT EXISTS incident_chat_messages (
            id SERIAL PRIMARY KEY,
            incident_id INTEGER NOT NULL,
            sender_role VARCHAR(32) NOT NULL,
            sender_id VARCHAR(128),
            sender_name VARCHAR(255),
            text TEXT,
            attachment_json TEXT,
            deleted_by_customer BOOLEAN DEFAULT FALSE,
            deleted_by_garage BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMPTZ DEFAULT NOW()
        )
    """))
    db.execute(text("""
        ALTER TABLE incident_chat_messages
        ADD COLUMN IF NOT EXISTS deleted_by_customer BOOLEAN DEFAULT FALSE
    """))
    db.execute(text("""
        ALTER TABLE incident_chat_messages
        ADD COLUMN IF NOT EXISTS deleted_by_garage BOOLEAN DEFAULT FALSE
    """))
    db.execute(text("""
        CREATE TABLE IF NOT EXISTS chat_user_presence (
            role VARCHAR(32) NOT NULL,
            user_key VARCHAR(255) NOT NULL,
            online BOOLEAN DEFAULT FALSE,
            last_seen TIMESTAMPTZ DEFAULT NOW(),
            PRIMARY KEY (role, user_key)
        )
    """))
    db.commit()


def _decode_jwt_token(token: Optional[str]) -> Optional[dict]:
    if not token:
        return None
    try:
        raw = token.replace("Bearer ", "").strip()
        return jwt.decode(raw, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return None


def _lookup_garage_name(db: Session, garage_id: str, fallback: Optional[str] = None) -> str:
    try:
        row = db.execute(
            text("SELECT garage_name FROM garages WHERE garage_id = :gid LIMIT 1"),
            {"gid": str(garage_id)},
        ).fetchone()
        if row and row.garage_name:
            return str(row.garage_name)
    except Exception:
        db.rollback()
    return str(fallback or garage_id)


def _resolve_user_from_cookies_and_role(
    db: Session,
    cookies: dict,
    requested_role: Optional[str] = None,
    header_auth: Optional[str] = None,
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """
    Hurejesha (role, user_id, display_name).
    Huzingatia requested_role ('garage' au 'customer') ikiwa token husika ipo,
    ili cookie ya mteja isifunike session ya gereji na kinyume chake.
    """
    cust_token = cookies.get("okoa_customer_token")
    gar_token = cookies.get("okoa_auth_token") or header_auth

    cust_payload = _decode_jwt_token(cust_token)
    gar_payload = _decode_jwt_token(gar_token)

    def _build_garage() -> Optional[Tuple[str, str, str]]:
        if not gar_payload:
            return None
        gid = gar_payload.get("garage_id") or gar_payload.get("sub")
        if not gid:
            return None
        gname = _lookup_garage_name(db, str(gid), gar_payload.get("garage_name"))
        return ("garage", str(gid), gname)

    def _build_customer() -> Optional[Tuple[str, str, str]]:
        if not cust_payload:
            return None
        cid = cust_payload.get("sub") or cust_payload.get("customer_id") or cust_payload.get("phone")
        cname = cust_payload.get("customer_name") or cust_payload.get("name") or cust_payload.get("phone") or "Mteja"
        return ("customer", str(cid or cname), str(cname))

    if requested_role == "garage":
        g = _build_garage()
        if g:
            return g
    elif requested_role == "customer":
        c = _build_customer()
        if c:
            return c

    g = _build_garage()
    c = _build_customer()
    if g and not c:
        return g
    if c and not g:
        return c
    if g and c:
        return g if requested_role == "garage" else c
    return (None, None, None)


def _get_peer_key_for_room(db: Session, incident_id: int, viewer_role: str) -> Tuple[str, str]:
    """
    Hurejesha (peer_role, peer_user_key) kwa chumba husika.
    """
    inc = None
    if IncidentRequest is not None:
        try:
            inc = db.query(IncidentRequest).filter(IncidentRequest.incident_id == incident_id).first()
        except Exception:
            db.rollback()
            inc = None

    if viewer_role == "garage":
        cust_key = "customer_room"
        if inc:
            cust_key = str(getattr(inc, "customer_phone", None) or getattr(inc, "customer_name", None) or f"inc_{incident_id}")
        return ("customer", cust_key)
    else:
        gar_key = str(getattr(inc, "assigned_garage_id", None) or "garage_room") if inc else "garage_room"
        return ("garage", gar_key)


def _set_presence(db: Session, role: str, user_key: str, online: bool) -> dict:
    _ensure_chat_tables(db)
    now_dt = datetime.now(timezone.utc)
    db.execute(
        text("""
            INSERT INTO chat_user_presence (role, user_key, online, last_seen)
            VALUES (:role, :user_key, :online, :last_seen)
            ON CONFLICT (role, user_key)
            DO UPDATE SET online = EXCLUDED.online, last_seen = EXCLUDED.last_seen
        """),
        {"role": role, "user_key": user_key, "online": online, "last_seen": now_dt},
    )
    db.commit()
    return {"online": online, "last_seen": now_dt.isoformat()}


def _get_presence(db: Session, role: str, user_key: str) -> dict:
    _ensure_chat_tables(db)
    row = db.execute(
        text("SELECT online, last_seen FROM chat_user_presence WHERE role = :role AND user_key = :user_key"),
        {"role": role, "user_key": user_key},
    ).fetchone()
    if not row:
        return {"online": False, "last_seen": None}
    dt = _parse_dt(row.last_seen)
    return {"online": bool(row.online), "last_seen": dt.isoformat() if dt else None}


class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, List[Tuple[WebSocket, str, str]]] = {}

    async def connect(self, room_id: str, websocket: WebSocket, role: str, user_key: str):
        await websocket.accept()
        self.active_connections.setdefault(room_id, []).append((websocket, role, user_key))

    def disconnect(self, room_id: str, websocket: WebSocket):
        conns = self.active_connections.get(room_id, [])
        self.active_connections[room_id] = [item for item in conns if item[0] is not websocket]
        if not self.active_connections[room_id]:
            self.active_connections.pop(room_id, None)

    def is_role_connected(self, room_id: str, role: str) -> bool:
        for _, r, _ in self.active_connections.get(room_id, []):
            if r == role:
                return True
        return False

    async def broadcast_to_room(self, room_id: str, message: dict):
        dead = []
        for ws, _, _ in self.active_connections.get(room_id, []):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(room_id, ws)


manager = ConnectionManager()


@router.get("/chat/history/{incident_id}")
def get_chat_history(
    incident_id: int,
    request: Request,
    role: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    _ensure_chat_tables(db)
    resolved_role, _, _ = _resolve_user_from_cookies_and_role(
        db=db,
        cookies=dict(request.cookies),
        requested_role=role,
        header_auth=request.headers.get("Authorization"),
    )
    effective_role = resolved_role or (role if role in ("customer", "garage") else "customer")

    if effective_role == "garage":
        rows = db.execute(
            text("""
                SELECT id, incident_id, sender_role, sender_id, sender_name, text, attachment_json, created_at
                FROM incident_chat_messages
                WHERE incident_id = :inc_id AND COALESCE(deleted_by_garage, FALSE) = FALSE
                ORDER BY id ASC
            """),
            {"inc_id": incident_id},
        ).fetchall()
    else:
        rows = db.execute(
            text("""
                SELECT id, incident_id, sender_role, sender_id, sender_name, text, attachment_json, created_at
                FROM incident_chat_messages
                WHERE incident_id = :inc_id AND COALESCE(deleted_by_customer, FALSE) = FALSE
                ORDER BY id ASC
            """),
            {"inc_id": incident_id},
        ).fetchall()

    result = []
    for r in rows:
        att = None
        if r.attachment_json:
            try:
                att = json.loads(r.attachment_json)
            except Exception:
                att = None
        dt = _parse_dt(r.created_at)
        result.append({
            "id": r.id,
            "incident_id": r.incident_id,
            "sender_role": r.sender_role,
            "sender_id": r.sender_id,
            "sender_name": r.sender_name,
            "text": r.text or "",
            "attachment": att,
            "timestamp": dt.isoformat() if dt else _now_iso(),
        })
    return JSONResponse(content=result)


@router.get("/chat/presence/{incident_id}")
def get_peer_presence(
    incident_id: int,
    request: Request,
    role: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    resolved_role, _, _ = _resolve_user_from_cookies_and_role(
        db=db,
        cookies=dict(request.cookies),
        requested_role=role,
        header_auth=request.headers.get("Authorization"),
    )
    viewer_role = resolved_role or (role if role in ("customer", "garage") else "customer")
    peer_role, peer_key = _get_peer_key_for_room(db, incident_id, viewer_role)
    pres = _get_presence(db, peer_role, peer_key)
    live_socket_online = manager.is_role_connected(str(incident_id), peer_role)
    return JSONResponse(content={
        "online": bool(pres.get("online") or live_socket_online),
        "last_seen": pres.get("last_seen"),
    })


@router.post("/chat/upload-media/{incident_id}")
async def upload_chat_media(
    incident_id: int,
    request: Request,
    file: UploadFile = File(...),
    role: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    _ = _resolve_user_from_cookies_and_role(
        db=db,
        cookies=dict(request.cookies),
        requested_role=role,
        header_auth=request.headers.get("Authorization"),
    )
    ext = os.path.splitext(file.filename or "")[1].lower()
    content_type = (file.content_type or "").lower()

    if content_type.startswith("image/") or ext in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
        kind = "image"
    elif content_type.startswith("video/") or ext in {".mp4", ".mov", ".webm", ".mkv"}:
        kind = "video"
    else:
        kind = "document"

    safe_name = f"inc_{incident_id}_{uuid.uuid4().hex[:10]}{ext or '.bin'}"
    dest_path = os.path.join(UPLOAD_DIR, safe_name)
    with open(dest_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    url = f"/static/uploads/chat/{safe_name}"
    return JSONResponse(content={
        "kind": kind,
        "name": file.filename or safe_name,
        "url": url,
    })


@router.post("/chat/messages/{message_id}/delete")
async def delete_chat_message(
    message_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    _ensure_chat_tables(db)
    body = {}
    try:
        body = await request.json()
    except Exception:
        body = {}

    requested_role = body.get("role") or request.query_params.get("role")
    resolved_role, _, _ = _resolve_user_from_cookies_and_role(
        db=db,
        cookies=dict(request.cookies),
        requested_role=requested_role,
        header_auth=request.headers.get("Authorization"),
    )
    effective_role = resolved_role or (requested_role if requested_role in ("customer", "garage") else "customer")

    row = db.execute(
        text("SELECT id FROM incident_chat_messages WHERE id = :mid"),
        {"mid": message_id},
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Message not found")

    if effective_role == "garage":
        db.execute(
            text("UPDATE incident_chat_messages SET deleted_by_garage = TRUE WHERE id = :mid"),
            {"mid": message_id},
        )
    else:
        db.execute(
            text("UPDATE incident_chat_messages SET deleted_by_customer = TRUE WHERE id = :mid"),
            {"mid": message_id},
        )
    db.commit()
    return JSONResponse(content={"status": "deleted", "id": message_id, "role": effective_role})


@router.websocket("/ws/connect/{room_id}")
async def websocket_room_endpoint(
    websocket: WebSocket,
    room_id: str,
    role: Optional[str] = Query(default=None),
):
    db = SessionLocal()
    resolved_role = None
    user_key = "anonymous"
    display_name = "User"

    try:
        _ensure_chat_tables(db)
        r_role, r_uid, r_name = _resolve_user_from_cookies_and_role(
            db=db,
            cookies=dict(websocket.cookies),
            requested_role=role,
            header_auth=websocket.headers.get("Authorization"),
        )
        resolved_role = r_role or (role if role in ("customer", "garage") else "customer")
        user_key = r_uid or f"{resolved_role}_{room_id}"
        display_name = r_name or ("Garage" if resolved_role == "garage" else "Mteja")

        await manager.connect(room_id, websocket, resolved_role, user_key)
        pres_info = _set_presence(db, resolved_role, user_key, True)

        await manager.broadcast_to_room(room_id, {
            "type": "presence",
            "room_id": room_id,
            "role": resolved_role,
            "online": True,
            "last_seen": pres_info["last_seen"],
        })

        try:
            inc_int = int(room_id)
        except ValueError:
            inc_int = None

        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type", "chat")

            if msg_type == "chat":
                text_val = (data.get("text") or "").strip()
                attachment = data.get("attachment")
                client_msg_id = data.get("client_msg_id")
                ts_val = data.get("timestamp") or _now_iso()
                parsed_ts = _parse_dt(ts_val) or datetime.now(timezone.utc)

                if not text_val and not attachment:
                    continue

                saved_id = None
                if inc_int is not None:
                    inserted = db.execute(
                        text("""
                            INSERT INTO incident_chat_messages
                            (incident_id, sender_role, sender_id, sender_name, text, attachment_json, created_at)
                            VALUES (:inc_id, :s_role, :s_id, :s_name, :txt, :att_json, :dt)
                            RETURNING id
                        """),
                        {
                            "inc_id": inc_int,
                            "s_role": resolved_role,
                            "s_id": user_key,
                            "s_name": display_name,
                            "txt": text_val,
                            "att_json": json.dumps(attachment) if attachment else None,
                            "dt": parsed_ts,
                        },
                    ).fetchone()
                    db.commit()
                    if inserted:
                        saved_id = inserted.id

                await manager.broadcast_to_room(room_id, {
                    "type": "chat",
                    "id": saved_id,
                    "client_msg_id": client_msg_id,
                    "room_id": room_id,
                    "sender_role": resolved_role,
                    "sender_id": user_key,
                    "sender_name": display_name,
                    "text": text_val,
                    "attachment": attachment,
                    "timestamp": parsed_ts.isoformat(),
                })
            else:
                await manager.broadcast_to_room(room_id, {
                    **data,
                    "room_id": room_id,
                    "sender_role": resolved_role,
                })

    except WebSocketDisconnect:
        manager.disconnect(room_id, websocket)
        if resolved_role and not manager.is_role_connected(room_id, resolved_role):
            pres_info = _set_presence(db, resolved_role, user_key, False)
            try:
                await manager.broadcast_to_room(room_id, {
                    "type": "presence",
                    "room_id": room_id,
                    "role": resolved_role,
                    "online": False,
                    "last_seen": pres_info["last_seen"],
                })
            except Exception:
                pass
    except Exception as e:
        manager.disconnect(room_id, websocket)
        print(f"[WS Error room={room_id}]: {e}")
    finally:
        db.close()