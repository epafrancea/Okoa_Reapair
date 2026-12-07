import os
from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv

# Kusoma environment variables kutoka .env
load_dotenv()

# URL ya database (Unaweza kubadilisha password na jina la database yako hapa au kwenye .env)
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:Mkobatux%4001@localhost:5432/tira_garage_db")

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

# Dependency ya kupata database session kwenye FastAPI endpoints
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()