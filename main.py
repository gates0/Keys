import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import List
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel
import jwt

# --- SQLALCHEMY IMPORTS ---
from sqlalchemy import create_engine, Column, String, Integer, DateTime, Boolean, JSON
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session

# --- CONFIGURATION ---
SECRET_KEY = "your-super-secret-server-key-keep-it-safe"
ALGORITHM = "HS256"

DATABASE_URL = os.getenv("DATABASE_URL")

# --- DATABASE SETUP ---
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# --- DATABASE MODEL ---
class LicenseDB(Base):
    __tablename__ = "licenses"

    license_key = Column(String, primary_key=True, index=True)
    is_active = Column(Boolean, default=True)
    max_devices = Column(Integer, default=1)
    activated_devices = Column(JSON, default=list)  # Stores desktop hardware IDs as a JSON list
    expires_at = Column(DateTime(timezone=True))

# Create tables if they do not exist
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Persistent Bulk Software Licensing API")

# --- HELPER FUNCTION TO SEED DATA ---
def bulk_generate_keys(db: Session, count: int = 100, max_devices: int = 1, duration_days: int = 365) -> List[str]:
    """Generates unique keys, checks for duplicates, and saves them to the database."""
    generated_keys = []
    expiration = datetime.now(timezone.utc) + timedelta(days=duration_days)

    for _ in range(count):
        raw_key = secrets.token_hex(8).upper()
        formatted_key = "-".join([raw_key[i:i+4] for i in range(0, len(raw_key), 4)])

        existing = db.query(LicenseDB).filter(LicenseDB.license_key == formatted_key).first()
        if existing:
            continue

        db_license = LicenseDB(
            license_key=formatted_key,
            is_active=True,
            max_devices=max_devices,
            activated_devices=[],
            expires_at=expiration
        )
        db.add(db_license)
        generated_keys.append(formatted_key)

    db.commit()
    return generated_keys


# --- DATABASE SEEDING ON STARTUP ---
@app.on_event("startup")
def startup_event():
    """Seeds the DB only if it is completely empty."""
    db = SessionLocal()
    try:
        existing_count = db.query(LicenseDB).count()
        if existing_count == 0:
            keys = bulk_generate_keys(db, count=100, max_devices=1, duration_days=365)
            print("\n" + "="*50)
            print(f" DATABASE WAS EMPTY. SEEDED {len(keys)} KEYS:")
            print("="*50)
            for index, key in enumerate(keys, 1):
                print(f"{index:03d}: {key}")
            print("="*50 + "\n")
        else:
            print(f"\nDatabase already contains {existing_count} keys. Skipping seeding.\n")
    finally:
        db.close()


# --- PYDANTIC SCHEMAS ---
class ActivationRequest(BaseModel):
    license_key: str
    hardware_id: str

class ActivationResponse(BaseModel):
    status: str
    license_token: str

class VerifyRequest(BaseModel):
    hardware_id: str

class VerifyResponse(BaseModel):
    status: str
    message: str


# --- ENDPOINTS ---

@app.get("/licenses/list", response_model=List[str])
def list_available_keys():
    """Fetches all generated keys directly from the database."""
    db = SessionLocal()
    try:
        licenses = db.query(LicenseDB.license_key).all()
        return [lic.license_key for lic in licenses]
    finally:
        db.close()


@app.post("/licenses/verify", response_model=VerifyResponse)
def verify_hardware(payload: VerifyRequest):
    """Checks if a hardware ID is already registered to an active, non-expired license."""
    hw_id = payload.hardware_id.strip()
    current_time = datetime.now(timezone.utc)

    db = SessionLocal()
    try:
        licenses = db.query(LicenseDB).filter(LicenseDB.is_active == True).all()
        for lic in licenses:
            if hw_id in (lic.activated_devices or []):
                if lic.expires_at.replace(tzinfo=timezone.utc) < current_time:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Your license has expired. Please contact support."
                    )
                return {"status": "verified", "message": "Hardware ID is registered."}

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Hardware ID not registered."
        )
    finally:
        db.close()


@app.post("/licenses/activate", response_model=ActivationResponse)
def activate_license(payload: ActivationRequest):
    """Checks the database, pairs hardware, updates record, and signs token."""
    lic_key = payload.license_key.strip()
    hw_id = payload.hardware_id.strip()

    db = SessionLocal()
    try:
        # 1. Verify key exists in DB
        lic = db.query(LicenseDB).filter(LicenseDB.license_key == lic_key).first()
        if not lic:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid license key.")

        # 2. Check status and expiration
        if not lic.is_active:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This license has been disabled.")

        current_time = datetime.now(timezone.utc)
        if lic.expires_at.replace(tzinfo=timezone.utc) < current_time:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This license has expired.")

        # 3. Check hardware pairing limits
        devices = list(lic.activated_devices)

        if hw_id not in devices:
            if len(devices) >= lic.max_devices:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Device limit reached for this key.")

            devices.append(hw_id)
            lic.activated_devices = devices
            db.commit()

        # 4. Generate signed cryptographic web token
        token_payload = {
            "lic": lic_key,
            "hw": hw_id,
            "exp": int(lic.expires_at.timestamp()),
            "iss": "ManualLicensingServer"
        }

        signed_jwt = jwt.encode(token_payload, SECRET_KEY, algorithm=ALGORITHM)

        return {
            "status": "activated",
            "license_token": signed_jwt
        }
    finally:
        db.close()
