# app/translations.py

TRANSLATIONS = {
    "en": {
        "welcome": "Welcome to TIRA Garage System",
        "find_garage": "Find Nearest Garage",
        "emergency_title": "Report Emergency",
        "status_pending": "Pending",
    },
    "sw": {
        "welcome": "Karibu kwenye Mfumo wa Garage",
        "find_garage": "Tafuta Garage Iliyo Karibu",
        "emergency_title": "Ripoti Dharura",
        "status_pending": "Inasubiri",
    }
}

def translate(key: str, lang: str = "sw") -> str:
    if lang not in TRANSLATIONS:
        lang = "sw"
    return TRANSLATIONS[lang].get(key, key)