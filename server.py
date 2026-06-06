import sqlite3
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel

app = FastAPI(title="Software Activation API")
DB_FILE = "licenses.db"

# ✅ UPDATED: The model now only expects the license key from your launcher
class ActivationRequest(BaseModel):
    license_key: str

def init_db():
    """Creates the license database table and populates dummy test keys."""
    with sqlite3.connect(DB_FILE) as conn:
        # ✅ UPDATED: Stripped hardware_id tracking column out of the schema completely
        conn.execute('''CREATE TABLE IF NOT EXISTS licenses (
                            license_key TEXT PRIMARY KEY,
                            is_activated INTEGER DEFAULT 0)''')
        
        # Insert test keys securely (ignores them if they already exist)
        conn.execute("INSERT OR IGNORE INTO licenses (license_key) VALUES ('8FQ2M7XK9D4P1LWR')")
        conn.execute("INSERT OR IGNORE INTO licenses (license_key) VALUES ('T6NZ3JY8VQ1C5KMP')")
        conn.execute("INSERT OR IGNORE INTO licenses (license_key) VALUES ('H9R4WX2L7BDF8QTN')")
        conn.execute("INSERT OR IGNORE INTO licenses (license_key) VALUES ('P3K8MZ1VY6JQ4RLC')")
        conn.execute("INSERT OR IGNORE INTO licenses (license_key) VALUES ('D7XT2QNM5K8W1YFH')")
        conn.commit()

# Initialize database table structural setup on startup
init_db()

@app.post("/api/activate")
async def activate_license(request: ActivationRequest):
    key = request.license_key.strip()

    # ✅ UPDATED: Only checks if the key text parameter is provided
    if not key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, 
            detail="Missing license key parameter."
        )

    with sqlite3.connect(DB_FILE) as conn:
        cursor = conn.cursor()
        # ✅ UPDATED: Only queries for the license existence state
        cursor.execute("SELECT is_activated FROM licenses WHERE license_key = ?", (key,))
        row = cursor.fetchone()

        if not row:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, 
                detail="Invalid license key."
            )

        is_activated = row[0]

        # Case 1: Fresh activation (Key is unused)
        if is_activated == 0:
            cursor.execute("UPDATE licenses SET is_activated = 1 WHERE license_key = ?", (key,))
            conn.commit()
            return {"status": "success", "message": "Activation successful!"}

        # Case 2: Key is valid and already active (Allows continuous use)
        if is_activated == 1:
            return {"status": "success", "message": "License verified successfully!"}

if __name__ == '__main__':
    import uvicorn
    # Runs locally for testing. Open http://127.0.0 to view live docs
    uvicorn.run(app, host='0.0.0.0', port=8000)
