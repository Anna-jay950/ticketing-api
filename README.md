# Event Ticketing & Seat Reservation API

## 1. What it is
This is a backend API for booking tickets to events like cinemas, festivals, and concerts. Only admins can create events and seats, and customers can browse and buy tickets without needing an account (using their email and a temporary hold token). It solves the **double-booking problem**: even if 20, 50, or 100 people try to book the exact same seat at the exact same moment, only one person gets it.

## 2. How to run it
### Prerequisites
- **Python**
- **uv** (Python package and project manager)
- **PostgreSQL** (permanent storage for events, seats, bookings, and payments)
- **Redis** (temporary 5-minute seat holds)

**Start:**
```bash
uv run fastapi dev src/ticketing_api/main.py
```

## 3. How a booking works
1. **Setup:** An admin creates the event and its seats using the `X-Admin-Key` header.
2. **Hold:** The customer books seats and Redis holds them for 5 minutes, returning an `X-Hold-Token`.
3. **Payment:** The customer starts payment using `X-Hold-Token` and an `Idempotency-Key`.
4. **Webhook:** The payment company calls `POST /webhooks/payments` with a signed `charge.success` message.
5. **Confirmed:** The API verifies the message and marks the payment `SUCCESS`, booking `CONFIRMED`, and seats `BOOKED`.

## 4. Why I built it this way
- **Why lock the seats, and why always in the same order?** Locking prevents two people from updating the same seat together; sorting by ID prevents deadlocks where Ama locks seat 1 waiting for 2 while Kofi locks 2 waiting for 1.
- **Why are holds in Redis and bookings in PostgreSQL?** Redis supports automatic 5-minute expiry (TTL) and atomic locks, while PostgreSQL stores confirmed records permanently.
- **What does the idempotency key prevent?** The customer's app sends it so retrying a payment returns the original payment instead of charging them twice.
- **How do you know a webhook is real?** The payment company signs the raw body with our shared secret using HMAC-SHA512, and our API recomputes and compares the signature without ever sending the secret.
- **Who gets the seat when a payment arrives late, and why?** The late buyer still gets it if the seat is free in PostgreSQL and unheld in Redis; otherwise, it's marked `REFUND_NEEDED` to protect the new holder.

## 5. Proof
Run the 20-buyer concurrency test:
```bash
uv run python race.py
```
Result:
```text
Counter({409: 19, 201: 1})
```

## 6. What it doesn't do yet
- **Simulated payments:** Uses `fake_gateway.py` instead of a live payment provider.
- **Email notifications:** No automated emails are sent to customers for booking confirmations or updates.
- **Manual refunds:** Unfulfillable payments are only marked `REFUND_NEEDED` for an admin to send.
- **No customer login:** Uses guest checkout (email + hold token) since most ticket buyers only visit once.
The trade-off is that if a customer loses her hold_token, she can no longer check her booking status.
- **No ticket resending:** No endpoint is available to resend tickets to customers.