import os
import uuid
from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse

router = APIRouter()

UPLOAD_DIR = "app/static/uploads/chat"
os.makedirs(UPLOAD_DIR, exist_ok=True)


@router.post("/chat/upload-media/{request_id}")
async def upload_chat_media(request_id: str, file: UploadFile = File(...)):
    content_type = file.content_type or ""
    if content_type.startswith("image/"):
        kind = "image"
        default_ext = ".jpg"
    elif content_type.startswith("video/"):
        kind = "video"
        default_ext = ".mp4"
    else:
        raise HTTPException(status_code=400, detail="Ruhusu picha au video pekee.")

    ext = os.path.splitext(file.filename or "")[1].lower() or default_ext
    safe_name = f"{request_id}_{uuid.uuid4().hex}{ext}"
    file_path = os.path.join(UPLOAD_DIR, safe_name)

    data = await file.read()
    with open(file_path, "wb") as f:
        f.write(data)

    return JSONResponse({
        "status": "success",
        "kind": kind,
        "name": file.filename or safe_name,
        "url": f"/static/uploads/chat/{safe_name}",
    })