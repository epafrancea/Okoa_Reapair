from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String
from app.database import Base


class Incident(Base):
    __tablename__ = "incidents"

    id = Column("incident_id", Integer, primary_key=True, index=True)
    customer_id = Column(Integer, index=True, nullable=True)
    garage_id = Column(Integer, ForeignKey("garages.id"), nullable=True, index=True)
    insurer_id = Column(Integer, ForeignKey("insurers.id"), nullable=True, index=True)
    insurer_name = Column(String, nullable=True)
    policy_number = Column(String, nullable=True)
    vehicle_plate = Column(String, nullable=True)
    incident_type = Column(String, nullable=False)
    problem_description = Column(String, nullable=True)
    requires_towing = Column(Boolean, default=False)
    location_name = Column(String, nullable=True)
    latitude = Column(Float, nullable=False)
    longitude = Column(Float, nullable=False)
    photo_path = Column(String, nullable=True)
    video_path = Column(String, nullable=True)
    media_path = Column(String, nullable=True)
    status = Column(String, default="PENDING")
    created_at = Column(DateTime, default=datetime.utcnow)

    @property
    def incident_id(self):
        return self.id