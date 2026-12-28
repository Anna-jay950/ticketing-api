# Event Ticketing & Seat Reservation API

## 1. What it is
A backend API for booking tickets to events like cinemas, festivals and concerts. Only admins can create events and seats. Customers buy without an account, using their email and a temporary hold token. It solves the **double-booking problem**: when 20 people try to book the same seat at the same moment, only one gets it.

## Live demo
**Try it here:** https://ticketing-api-76ci.onrender.com/docs

- The first page can take about a minute to load
- Payments use Paystack **Test Mode**, so no real money is taken.
- Creating events and seats needs an admin key, which I share privately.

It is hosted on Render: the API runs as a web service, with PostgreSQL for permanent data and Key Value (Redis) for the 5-minute seat holds. Passwords and keys are stored as environment variables on Render, not in this repository.

## 2. How to run it
You need **Python 3.13**, **uv**, **PostgreSQL** and **Redis**.

1. Install the packages: `uv sync`
2. Create an empty PostgreSQL database.
3. Create a `.env` file:

```
DATABASE_URL=your database address
REDIS_URL=your Redis address
WEBHOOK_SECRET=any long random text
ADMIN_KEY=any long random text
PAYMENT_PROVIDER=fake
PAYSTACK_SECRET_KEY=only needed if the provider is paystack
```

4. Start Redis: `sudo service redis-server start`
5. Start the API: `uv run fastapi dev src/ticketing_api/main.py`
6. Open http://127.0.0.1:8000/docs

**Paying without Paystack:** put the payment's reference and amount in `fake_gateway.py`, then run `uv run python fake_gateway.py`.

**Paying with Paystack (Test Mode):** set `PAYMENT_PROVIDER=paystack`. To receive webhooks, the API needs a public address, such as a Cloudflare tunnel.

## 3. How a booking works
1. **Setup:** An admin creates the event and seats using the `X-Admin-Key` header.
2. **Hold:** The customer books seats. Redis holds them for 5 minutes, and the reply contains a `hold_token`.
3. **Payment:** The customer starts a payment with the `X-Hold-Token` and `Idempotency-Key` headers. With Paystack, the reply includes a `payment_url`.
4. **Webhook:** The payment company calls `POST /webhooks/payments` with a signed `charge.success` message.
5. **Confirmed:** The payment becomes `SUCCESS`, the booking `CONFIRMED` and the seats `BOOKED`.
6. **Expired:** If nobody pays in 5 minutes, the seats become available again.
7. **Late payment:** If the seats are still free, the booking is confirmed. Otherwise, the payment is marked `REFUND_NEEDED`.
8. **Repeated webhook:** It is ignored, because the payment is no longer `PENDING`.
9. **Missed webhook:** `POST /bookings/{booking_id}/payments/{reference}/check` asks Paystack whether the customer paid.

## 4. Why I built it this way
- **Why lock the seats, and always in the same order?** Locking stops two people changing the same seat together. The same order prevents deadlocks, where Ama locks seat 1 and waits for 2 while Kofi locks 2 and waits for 1.
- **Why are holds in Redis and bookings in PostgreSQL?** Redis can delete a hold by itself after 5 minutes (TTL). PostgreSQL stores bookings permanently.
- **What does the idempotency key prevent?** Retrying a payment returns the original one instead of charging the customer twice.
- **How do you know a webhook is real?** The payment company signs the message using HMAC-SHA512 and a shared secret. The API works out the signature again and compares them.
- **Who gets the seat when a payment arrives late?** The late buyer, if the seat is still free. If someone else holds or booked it, they keep it and the late buyer is marked for a refund.
- **Why do the webhook and the check share one function?** With two copies, changing one and forgetting the other could give customers different answers.
- **Why save the payment before contacting Paystack?** If the API crashed in between, a customer could pay with a reference we have no record of.

## 5. Proof
With the API running, set `EVENT_ID`, `SEAT_A` and `SEAT_B` in `race.py` to free seats, then run:

```bash
uv run python race.py
```

20 buyers, one winner:

```text
Counter({409: 19, 201: 1})
```

## 6. What it doesn't do yet
- **Real money:** Paystack has only been used in Test Mode.
- **Automatic refunds:** Payments are marked `REFUND_NEEDED`, and an admin must send the money.
- **Automatic payment checks:** Someone has to call the check endpoint.
- **Emails:** Tickets are not emailed or resent.
- **Customer login:** Most buyers only visit once, so they check out as guests. If they lose their `hold_token`, they can't check their booking.