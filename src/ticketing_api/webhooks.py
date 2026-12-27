import hashlib
import hmac
import os
from dotenv import load_dotenv
from fastapi import Header, HTTPException, Request
from ticketing_api.logging_setup import logger
from ticketing_api.paystack import PAYSTACK_SECRET_KEY

load_dotenv()

WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]


async def verified_body(
    request: Request,
    gateway_signature: str | None = Header(None, alias="X-Gateway-Signature"),
    paystack_signature: str | None = Header(None, alias="X-Paystack-Signature"),
) -> bytes:
    raw = await request.body()

    if paystack_signature and PAYSTACK_SECRET_KEY:
        secret, signature = PAYSTACK_SECRET_KEY, paystack_signature
    elif gateway_signature:
        secret, signature = WEBHOOK_SECRET, gateway_signature
    else:
        logger.warning(
            "webhook_rejected",
            extra={"details": {"reason": "missing_signature"}},
        )
        raise HTTPException(status_code=401, detail="Missing signature")

    expected = hmac.new(secret.encode(), raw, hashlib.sha512).hexdigest()
    if not hmac.compare_digest(expected.encode(), signature.encode()):
        logger.warning(
            "webhook_rejected",
            extra={"details": {"reason": "invalid_signature"}},
        )
        raise HTTPException(status_code=401, detail="Invalid signature")

    return raw