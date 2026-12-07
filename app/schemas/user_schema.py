# app/schemas/user_schema.py
from pydantic import BaseModel, Field

class UserCreate(BaseModel):
    full_name: str = Field(..., min_length=3, max_length=100)
    phone_number: str = Field(..., min_length=10, max_length=15)
    role: str = Field(default="CUSTOMER")  # CUSTOMER, GARAGE, ADMIN

class UserResponse(BaseModel):
    user_id: int
    full_name: str
    phone_number: str
    role: str

    class Config:
        from_attributes = True