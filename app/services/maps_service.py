# app/services/maps_service.py
import httpx
import os

GOOGLE_API_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "WEKA_API_KEY_YAKO_HAPA")

async def fetch_nearby_garages(lat: float, lng: float, radius: int = 5000):
    """
    Inatafuta garage za karibu kulingana na eneo la mteja (GPS latitude na longitude)
    """
    url = "https://maps.googleapis.com/maps/api/place/nearbysearch/json"
    params = {
        "location": f"{lat},{lng}",
        "radius": radius,
        "type": "car_repair",
        "key": GOOGLE_API_KEY
    }
    
    async with httpx.AsyncClient() as client:
        response = await client.get(url, params=params)
        
    if response.status_code != 200:
        return {"status": "error", "message": "Imeshindikana kuunganisha na ramani"}
        
    data = response.json()
    garages = []
    
    for place in data.get("results", []):
        garages.append({
            "name": place.get("name"),
            "address": place.get("vicinity"),
            "rating": place.get("rating", 0.0),
            "latitude": place["geometry"]["location"]["lat"],
            "longitude": place["geometry"]["location"]["lng"],
            "is_tira_verified": False
        })
        
    return {
        "status": "success",
        "total": len(garages),
        "garages": garages
    }