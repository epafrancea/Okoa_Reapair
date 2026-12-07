from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.user import GarageModel

router = APIRouter(prefix="/garage", tags=["Garage Portal"])
templates = Jinja2Templates(directory="app/templates")

@router.get("/dashboard", response_class=HTMLResponse)
async def garage_dashboard(request: Request, db: Session = Depends(get_db)):
    try:
        # 1. Tafuta gereji ya kwanza kwenye database ya PostgreSQL
        db_garage = db.query(GarageModel).first()
        
        if db_garage:
            garage_data = {
                "garage_name": db_garage.garage_name,
                "garage_id": db_garage.garage_id,
                "latitude": db_garage.latitude if db_garage.latitude else -6.7924,
                "longitude": db_garage.longitude if db_garage.longitude else 39.2083
            }
        else:
            garage_data = {
                "garage_name": "Gereji Yangu (Demo)",
                "garage_id": "GARAGE-DSM-0000",
                "latitude": -6.7924,
                "longitude": 39.2083
            }

        incoming_requests = [
            {
                "id": 101,
                "customer_name": "Juma Ally",
                "car_model": "Toyota IST (T 456 ABC)",
                "issue": "Gurudumu limepasuka na hana spare tyre",
                "location": "Kinondoni Studio",
                "latitude": -6.7924,
                "longitude": 39.2083,
                "time": "Dakika 2 zilizopita"
            }
        ]

        # 2. Rudisha TemplateResponse kwa mtindo sahihi wa Starlette
        return templates.TemplateResponse(
            request,
            "garage/dashboard.html",
            {
                "garage": garage_data,
                "incoming_requests": incoming_requests
            }
        )
        
    except Exception as e:
        print(f"[DASHBOARD ERROR]: {str(e)}")
        return HTMLResponse(content=f"<h3>Hitilafu imetokea:</h3><p>{str(e)}</p>", status_code=500)