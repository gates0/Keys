import os
from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel
import psycopg2
from dotenv import load_dotenv

# Load environment variables locally
load_dotenv()

app = FastAPI(title="Software Activation API")

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL environment variable is not set")


class ActivationRequest(BaseModel):
    license_key: str


def get_connection():
    return psycopg2.connect(DATABASE_URL)


def init_db():
    """Create table and seed test license keys."""
    with get_connection() as conn:
        with conn.cursor() as cursor:

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS licenses (
                    license_key TEXT PRIMARY KEY,
                    is_activated BOOLEAN DEFAULT FALSE
                )
            """)

            test_keys = [
                "8FQ2M7XK9D4P1LWR",
                "T6NZ3JY8VQ1C5KMP",
                "H9R4WX2L7BDF8QTN",
                "P3K8MZ1VY6JQ4RLC",
                "D7XT2QNM5K8W1YFH"
            ]

            for key in test_keys:
                cursor.execute("""
                    INSERT INTO licenses (license_key)
                    VALUES (%s)
                    ON CONFLICT (license_key) DO NOTHING
                """, (key,))

        conn.commit()


# Run database initialization on startup
init_db()


@app.get("/")
async def root():
    return {"status": "online", "message": "Software Activation API is running"}


@app.post("/api/activate")
async def activate_license(request: ActivationRequest):

    key = request.license_key.strip()

    if not key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing license key parameter."
        )

    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:

                cursor.execute(
                    """
                    SELECT is_activated
                    FROM licenses
                    WHERE license_key = %s
                    """,
                    (key,)
                )

                row = cursor.fetchone()

                if not row:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Invalid license key."
                    )

                is_activated = row[0]

                # First activation
                if not is_activated:
                    cursor.execute(
                        """
                        UPDATE licenses
                        SET is_activated = TRUE
                        WHERE license_key = %s
                        """,
                        (key,)
                    )

                    conn.commit()

                    return {
                        "status": "success",
                        "message": "Activation successful!"
                    }

                # Already activated
                return {
                    "status": "success",
                    "message": "License verified successfully!"
                }

    except HTTPException:
        raise

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database error: {str(e)}"
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", 8000)),
        reload=True
    )
