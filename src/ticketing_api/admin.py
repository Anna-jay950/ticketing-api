import hmac
import os
from dotenv import load_dotenv
from fastapi import Header, HTTPException

load_dotenv()

ADMIN_KEY = os.environ["ADMIN_KEY"]


def admin_only(x_admin_key: str = Header(..., alias="X-Admin-Key")):
    if not hmac.compare_digest(x_admin_key.encode(), ADMIN_KEY.encode()):
        raise HTTPException(status_code=403, detail="Admin access required")