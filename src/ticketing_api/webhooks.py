import hashlib
import hmac
import os
from dotenv import load_dotenv
from fastapi import Header, HTTPException, Request
from ticketing_api.logging_setup import logger

load_dotenv()

WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]


async def verified_body(
    request: Request,
    signature: str = Header(alias="X-Gateway-Signature"),
) -> bytes:
    raw = await request.body()
    expected = hmac.new(WEBHOOK_SECRET.encode(), raw, hashlib.sha512).hexdigest()
    if not hmac.compare_digest(expected.encode(), signature.encode()):
        logger.warning(
            "webhook_rejected",
            extra={"details": {"reason": "invalid_signature"}},
        )
        raise HTTPException(status_code=401, detail="Invalid signature")
    return raw