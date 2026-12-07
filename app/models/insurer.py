from datetime import datetime
from sqlalchemy import Column, DateTime, Integer, String
from app.database import Base


class InsurerModel(Base):
    __tablename__ = "insurers"

    id = Column(Integer, primary_key=True, index=True)
    insurer_code = Column(String, unique=True, index=True, nullable=False)
    company_name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    phone = Column(String, unique=True, index=True, nullable=False)
    password = Column(String, nullable=False)
    status = Column(String, default="APPROVED")
    created_at = Column(DateTime, default=datetime.utcnow)