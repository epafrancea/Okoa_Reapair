# app/services/file_uploader.py
import shutil
import os
from fastapi import UploadFile, HTTPException

UPLOAD_DIR = "app/static/uploads/incidents"

# Hakikisha folda ya kuhifadhi picha ipo
os.makedirs(UPLOAD_DIR, exist_ok=True)

async def save_incident_photo(file: UploadFile) -> str:
    """
    Inapokea picha ya dharura/ajali na kuihifadhi kwenye folda ya static/uploads/incidents
    """
    if not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Faili lazima liwe picha (image tu).")
    
    file_path = os.path.join(UPLOAD_DIR, file.filename)
    
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
        
    # Inarudisha njia (path) ya picha itakayohifadhiwa kwenye database
    return f"/static/uploads/incidents/{file.filename}"