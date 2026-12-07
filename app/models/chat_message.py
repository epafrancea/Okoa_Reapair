from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text

from app.database import Base


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    room_id = Column(String(64), index=True, nullable=False)
    incident_id = Column(Integer, index=True, nullable=True)

    sender_role = Column(String(20), nullable=False)  # "customer" | "garage"
    sender_name = Column(String(150), nullable=True)

    text = Column(Text, nullable=True)
    attachment_url = Column(String(500), nullable=True)
    attachment_kind = Column(String(30), nullable=True)  # "image" | "video" | "document"
    attachment_name = Column(String(255), nullable=True)

    deleted_by_customer = Column(Boolean, default=False, nullable=False)
    deleted_by_garage = Column(Boolean, default=False, nullable=False)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)