import os

# Orodha ya subfolders zote
folders = [
    "app/models",
    "app/schemas",
    "app/routers",
    "app/services",
    "static/uploads/incidents",
    "templates/customer",
    "templates/garage",
    "templates/admin"
]

# Orodha ya mafaili (files) zote
files = [
    "app/__init__.py",
    "app/main.py",
    "app/database.py",
    "app/config.py",
    "app/models/__init__.py",
    "app/models/user.py",
    "app/models/garage.py",
    "app/models/incident.py",
    "app/schemas/__init__.py",
    "app/schemas/user_schema.py",
    "app/schemas/incident_schema.py",
    "app/routers/__init__.py",
    "app/routers/auth.py",
    "app/routers/customer.py",
    "app/routers/garage_portal.py",
    "app/routers/admin.py",
    "app/services/__init__.py",
    "app/services/maps_service.py",
    "app/services/file_uploader.py",
    "app/services/websocket_manager.py", # Hili ni kwa ajili ya Chat ya moja kwa moja
    ".env",
    "requirements.txt",
    "README.md"
]

# Tengeneza folders
for folder in folders:
    os.makedirs(folder, exist_ok=True)
    print(f"📁 Folder limetengenezwa: {folder}")

# Tengeneza files
for file in files:
    if not os.path.exists(file):
        with open(file, 'w') as f:
            pass # Inatengeneza faili tupu
        print(f"📄 Faili limetengenezwa: {file}")

print("✅ Umemaliza! Muundo wa mradi wako uko tayari.")