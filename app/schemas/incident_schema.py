# app/schemas/incident_schema.py
from pydantic import BaseModel
from typing import Optional
from datetime import datetime

class IncidentCreate(BaseModel):
    customer_id: int
    incident_type: str
    requires_towing: bool = False
    latitude: float
    longitude: float

class IncidentResponse(BaseModel):
    incident_id: int
    customer_id: int
    incident_type: str
    requires_towing: bool
    latitude: float
    longitude: float
    photo_path: Optional[str] = None
    status: str
    created_at: datetime

    class Config:
        from_attributes = True