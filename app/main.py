# app/main.py
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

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


@app.on_event("startup")
def startup_db_client():
    # Hutengeneza tables zote zilizo-importiwa juu ikiwemo chat_messages
    Base.metadata.create_all(bind=engine)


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