# app/main.py
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import text

# Pakia .env kabla ya ku-import models na routers ili os.getenv() isome thamani sahihi
ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=ENV_PATH, override=True)

from app.database import Base, engine  # noqa: E402
from app.models.chat_message import ChatMessage  # noqa: E402, F401
from app.models.incident import Incident  # noqa: E402, F401
from app.models.insurer import InsurerModel  # noqa: E402, F401
from app.models.user import CustomerModel, GarageModel  # noqa: E402, F401
from app.routers import admin, auth, customer, garage_portal, insurer, ws_chat  # noqa: E402
from app.translations import translate  # noqa: E402

app = FastAPI(
    title="OkoaRepair — TIRA Garage & Incident System",
    description="Mfumo wa uokoaji wa dharura za magari, magereji, na udhibiti wa TIRA",
    version="1.0.0",
)


def ensure_schema_columns() -> None:
    """Huongeza safu zote mpya zinazohitajika kwenye majedwali yaliyopo kama hazipo."""
    statements = [
        # Garages
        "ALTER TABLE garages ADD COLUMN IF NOT EXISTS latitude DOUBLE PRECISION;",
        "ALTER TABLE garages ADD COLUMN IF NOT EXISTS longitude DOUBLE PRECISION;",
        "ALTER TABLE garages ADD COLUMN IF NOT EXISTS status VARCHAR(50) DEFAULT 'ONLINE';",
        # Incidents (safu zote zinazotumiwa na SQLAlchemy model)
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS customer_id INTEGER;",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS garage_id INTEGER;",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS insurer_id INTEGER;",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS insurer_name VARCHAR(255);",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS policy_number VARCHAR(255);",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS vehicle_plate VARCHAR(100);",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS incident_type VARCHAR(150);",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS problem_description TEXT;",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS requires_towing BOOLEAN DEFAULT FALSE;",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS location_name VARCHAR(255);",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS latitude DOUBLE PRECISION;",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS longitude DOUBLE PRECISION;",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS photo_path TEXT;",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS video_path TEXT;",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS media_path TEXT;",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS status VARCHAR(50) DEFAULT 'PENDING';",
        "ALTER TABLE incidents ADD COLUMN IF NOT EXISTS created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;",
    ]
    with engine.begin() as conn:
        for stmt in statements:
            conn.execute(text(stmt))


@app.on_event("startup")
def startup_db_client():
    Base.metadata.create_all(bind=engine)
    ensure_schema_columns()


app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

app.include_router(auth.router)
app.include_router(customer.router)
app.include_router(garage_portal.router)
app.include_router(admin.router)
app.include_router(insurer.router)
app.include_router(ws_chat.router)


@app.get("/", response_class=HTMLResponse)
async def root(request: Request, lang: str = Query("sw", description="Chagua lugha: sw au en")):
    welcome_text = translate("welcome", lang)
    find_btn_text = translate("find_garage", lang)

    return templates.TemplateResponse(
        request=request,
        name="customer/home.html",
        context={
            "language": lang,
            "welcome_message": welcome_text,
            "button_text": find_btn_text,
        },
    )
