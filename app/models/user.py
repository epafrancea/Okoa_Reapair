from sqlalchemy import Column, Integer, String, Boolean, DateTime
from datetime import datetime
from app.database import Base

class CustomerModel(Base):
    __tablename__ = "customers"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    phone = Column(String, nullable=False)
    password = Column(String, nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class GarageModel(Base):
    __tablename__ = "garages"
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True, index=True) # Hii ndio Primary Key kuu ya table
    garage_id = Column(String, unique=True, index=True, nullable=False) # Hii ni unique string, sio primary key
    garage_name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    phone = Column(String, nullable=False)
    location = Column(String, nullable=False)
    password = Column(String, nullable=False)
    status = Column(String, default="APPROVED")
    created_at = Column(DateTime, default=datetime.utcnow)