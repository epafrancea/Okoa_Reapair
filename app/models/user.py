from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String
from app.database import Base


class CustomerModel(Base):
    __tablename__ = "customers"
    __table_args__ = {"extend_existing": True}

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    phone = Column(String, nullable=False)
    password = Column(String, nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class GarageModel(Base):
    __tablename__ = "garages"
    __table_args__ = {"extend_existing": True}

    id = Column(Integer, primary_key=True, index=True)  # Primary Key kuu ya table
    garage_id = Column(String, unique=True, index=True, nullable=False)  # Unique string identifier
    garage_name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    phone = Column(String, nullable=False)
    location = Column(String, nullable=False)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    password = Column(String, nullable=False)
    status = Column(String, default="APPROVED")
    created_at = Column(DateTime, default=datetime.utcnow)



