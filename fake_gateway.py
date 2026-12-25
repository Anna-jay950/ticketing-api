import hashlib
import hmac
import json
import os
import httpx
from dotenv import load_dotenv

load_dotenv()

WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]
URL = "http://127.0.0.1:8000/webhooks/payments"

body = json.dumps(
    {
        "event": "charge.success",
        "data": {"reference": "pay_replace_with_real_ref", "amount": 15000},
    }
).encode()

signature = hmac.new(WEBHOOK_SECRET.encode(), body, hashlib.sha512).hexdigest()

reply = httpx.post(
    URL,
    content=body,
    headers={"X-Gateway-Signature": signature},
)

print(reply.status_code, reply.text)