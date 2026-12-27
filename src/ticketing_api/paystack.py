import os
import httpx
from dotenv import load_dotenv

load_dotenv()

PAYMENT_PROVIDER = os.environ.get("PAYMENT_PROVIDER", "fake")
PAYSTACK_SECRET_KEY = os.environ.get("PAYSTACK_SECRET_KEY", "")


def get_payment_page(email: str, amount: int, reference: str) -> str:
    reply = httpx.post(
        "https://api.paystack.co/transaction/initialize",
        headers={"Authorization": f"Bearer {PAYSTACK_SECRET_KEY}"},
        json={"email": email, "amount": amount, "reference": reference},
        timeout=10,
    )
    reply.raise_for_status()
    return reply.json()["data"]["authorization_url"]

if __name__ == "__main__":
    print(get_payment_page("ama@example.com", 15000, "test-1"))