import httpx
from ticketing_api.paystack import PAYMENT_PROVIDER, get_payment_page, check_payment
from ticketing_api.admin import admin_only
from ticketing_api.errors import add_error_handlers
import json
from ticketing_api.webhooks import verified_body
import hashlib
import secrets
from datetime import datetime, timezone, timedelta
from ticketing_api.holds import HOLD_SECONDS, hold_seats, held_by_other
from fastapi import Depends, FastAPI, HTTPException, Header
from sqlalchemy import select
from sqlalchemy.orm import Session
from ticketing_api import models
from ticketing_api.database import Base, engine, get_session
from ticketing_api.models import Booking, BookingSeat, Event, Seat, Payment
from ticketing_api.schemas import BookingCreate, EventCreate, SeatCreate
from sqlalchemy.exc import IntegrityError
from ticketing_api.logging_setup import logger

app = FastAPI()
add_error_handlers(app)

Base.metadata.create_all(engine)


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/events")
def list_events(session: Session = Depends(get_session)):
    return session.scalars(select(Event)).all()


@app.post("/events", status_code=201, dependencies=[Depends(admin_only)])
def create_event(data: EventCreate, session: Session = Depends(get_session)):
    event = Event(**data.model_dump())
    session.add(event)
    session.commit()
    session.refresh(event)
    return event


@app.post("/events/{event_id}/seats", status_code=201, dependencies=[Depends(admin_only)])
def create_seat(
    event_id: int, data: SeatCreate, session: Session = Depends(get_session)
):
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")

    seat = Seat(event_id=event_id, **data.model_dump())
    session.add(seat)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409, detail="Seat with this number already exists for the event"
        )

    session.refresh(seat)
    return seat

@app.get("/events/{event_id}/seats")
def list_seats(event_id: int, session: Session = Depends(get_session)):
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")

    query = select(Seat).where(Seat.event_id == event_id).order_by(Seat.seat_number)

    return session.scalars(query).all()

@app.post("/events/{event_id}/bookings", status_code=201)
def create_booking(
    event_id: int, data: BookingCreate, session: Session = Depends(get_session)
):

    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")

    closes_at = event.ends_at or event.starts_at
    if closes_at <= datetime.now(timezone.utc):
        raise HTTPException(
            status_code=409, detail="Bookings for this event are closed"
        )
    
    seats = session.scalars(
        select(Seat).where(
            Seat.event_id == event_id, Seat.id.in_(data.seat_ids)
        ).order_by(Seat.id)
    .with_for_update()
    ).all()


    if len(seats) < len(data.seat_ids):
        raise HTTPException(status_code=404, detail="One or more seats not found")

    if any(seat.status != "AVAILABLE" for seat in seats):
        logger.warning(
            "booking_refused",
            extra={
                "details": {
                    "event_id": event_id,
                    "seat_ids": data.seat_ids,
                    "reason": "seat_already_booked",
                }
            },
        )
        raise HTTPException(
            status_code=409, detail="One or more seats are already booked"
        )

    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=HOLD_SECONDS)

    if not hold_seats([seat.id for seat in seats], token):
        logger.warning(
            "booking_refused",
            extra={
                "details": {
                    "event_id": event_id,
                    "seat_ids": data.seat_ids,
                    "reason": "seat_on_hold",
                }
            },
        )
        raise HTTPException(
            status_code=409, detail="One or more seats are on hold"
        )

    total_amount = sum(seat.price for seat in seats)
    booking = Booking(
        event_id=event_id,
        customer_email=data.customer_email,
        total_amount=total_amount,
        status="PENDING",
        hold_token_hash=token_hash,
        expires_at=expires_at
    )

    session.add(booking)
    session.flush()

    for seat in seats:
        session.add(BookingSeat(booking_id=booking.id, seat_id=seat.id))

    session.commit()
    session.refresh(booking)

    logger.info(
        "hold_created",
        extra={
            "details": {
                "booking_id": booking.id,
                "seat_ids": [seat.id for seat in seats],
            }
        },
    )

    return {
        "booking_id": booking.id,
        "status": booking.status,
        "total_amount": booking.total_amount,
        "expires_at": booking.expires_at,
        "hold_token": token,
    }

@app.post("/bookings/{booking_id}/payments", status_code=201)
def create_payment(
    booking_id: int,
    hold_token: str = Header(..., alias="X-Hold-Token"),
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    session: Session = Depends(get_session),
):
    # 1. Get the booking with the row-level lock
    booking = session.get(Booking, booking_id, with_for_update=True)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")

    # 2. Hash hold_token and compare against booking.hold_token_hash
    token_hash = hashlib.sha256(hold_token.encode()).hexdigest()
    if not booking.hold_token_hash or token_hash != booking.hold_token_hash:
        raise HTTPException(status_code=403, detail="Invalid hold token")

    # 3. Check if a payment already exists for this booking + idempotency_key
    existing_payment = session.scalar(
        select(Payment).where(
            Payment.booking_id == booking_id,
            Payment.idempotency_key == idempotency_key,
        )
    )
    if existing_payment is not None:
        logger.info(
            "payment_retried",
            extra={
                "details": {
                    "booking_id": booking_id,
                    "reference": existing_payment.reference,
                }
            },
        )
        add_payment_link(existing_payment, booking, session)
        return existing_payment

    # 4. Reject if booking isn't PENDING or hold has expired
    if booking.status != "PENDING" or (
        booking.expires_at is not None
        and booking.expires_at <= datetime.now(timezone.utc)
    ):
        raise HTTPException(
            status_code=409, detail="Booking is no longer pending or hold expired"
        )

    # 5. Create, save, and return the payment
    payment = Payment(
        booking_id=booking_id,
        reference=f"pay-{secrets.token_hex(8)}",
        idempotency_key=idempotency_key,
        amount=booking.total_amount,
    )
    session.add(payment)
    session.commit()
    session.refresh(payment)

    logger.info(
        "payment_started",
        extra={
            "details": {
                "booking_id": booking_id,
                "reference": payment.reference,
            }
        },
    )
    add_payment_link(payment, booking, session)
    return payment


@app.get("/bookings/{booking_id}")
def get_booking(
    booking_id: int,
    hold_token: str = Header(..., alias="X-Hold-Token"),
    session: Session = Depends(get_session),
):
    booking = session.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")

    token_hash = hashlib.sha256(hold_token.encode()).hexdigest()
    if not booking.hold_token_hash or token_hash != booking.hold_token_hash:
        raise HTTPException(status_code=403, detail="Invalid hold token")

    return {
        "booking_id": booking.id,
        "status": booking.status,
        "total_amount": booking.total_amount,
        "expires_at": booking.expires_at,
    }

def add_payment_link(payment: Payment, booking: Booking, session: Session):
    if payment.payment_url or PAYMENT_PROVIDER != "paystack":
        return
    try:
        payment.payment_url = get_payment_page(
            booking.customer_email, payment.amount, payment.reference
        )
    except httpx.HTTPError:
        logger.error(
            "paystack_failed",
            extra={"details": {"payment_id": payment.id}},
        )
        raise HTTPException(
            status_code=502, detail="Payment provider unavailable, try again"
        )
    session.commit()
    session.refresh(payment)

def settle_payment(reference: str, amount: int, session: Session):
    # Get the payment by reference with a row-level lock
    payment = session.scalar(
        select(Payment)
        .where(Payment.reference == reference)
        .with_for_update()
    )
    if payment is None:
        logger.warning(
    "payment_rejected",
    extra={"details": {"reference": reference, "reason": "payment_not_found"}},
)
        raise HTTPException(status_code=404, detail="Payment not found")

    # Verify the amount matches what we expect
    if amount != payment.amount:
        logger.warning(
    "payment_rejected",
    extra={"details": {"reference": reference, "reason": "payment_not_found"}},
)
        raise HTTPException(status_code=400, detail="Payment amount mismatch")

    # Case A: Same webhook message arrived twice — do nothing
    if payment.status != "PENDING":
        logger.info(
            "webhook_duplicate",
            extra={
                "details": {
                    "booking_id": payment.booking_id,
                    "reference": payment.reference,
                }
            },
        )
        return

    # Lock the booking, then lock its seats in a consistent order
    booking = session.get(Booking, payment.booking_id, with_for_update=True)
    seat_ids = select(BookingSeat.seat_id).where(BookingSeat.booking_id == booking.id)
    seats = session.scalars(
        select(Seat)
        .where(Seat.id.in_(seat_ids))
        .order_by(Seat.id)
        .with_for_update()
    ).all()

    # Cases B & C: Determine the exact reason if a refund is needed
    reason = None
    if booking.status != "PENDING":
        reason = "booking_already_closed"
    elif any(seat.status != "AVAILABLE" for seat in seats):
        reason = "seat_already_booked"
    elif held_by_other([seat.id for seat in seats], booking.hold_token_hash):
        reason = "held_by_other"

    if reason:
        payment.status = "REFUND_NEEDED"
        session.commit()
        logger.warning(
            "refund_needed",
            extra={
                "details": {
                    "booking_id": booking.id,
                    "reference": payment.reference,
                    "reason": reason,
                }
            },
        )
        return

    # Happy path: confirm payment, booking, and seats together
    payment.status = "SUCCESS"
    booking.status = "CONFIRMED"
    for seat in seats:
        seat.status = "BOOKED"

    session.commit()
    logger.info(
        "booking_confirmed",
        extra={
            "details": {
                "booking_id": booking.id,
                "reference": payment.reference,
            }
        },
    )


@app.post("/webhooks/payments")
def payment_webhook(
    raw: bytes = Depends(verified_body),
    session: Session = Depends(get_session),
):
    payload = json.loads(raw)

    # Ignore events we don't care about
    if payload.get("event") != "charge.success":
        return {"received": True}

    data = payload["data"]
    settle_payment(data["reference"], data["amount"], session)
    return {"received": True}


@app.post("/bookings/{booking_id}/payments/{reference}/check")
def check_booking_payment(
    booking_id: int,
    reference: str,
    hold_token: str = Header(..., alias="X-Hold-Token"),
    session: Session = Depends(get_session),
):
    # 1. Booking exists? (404)  Token correct? (403)
    booking = session.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")

    token_hash = hashlib.sha256(hold_token.encode()).hexdigest()
    if not booking.hold_token_hash or token_hash != booking.hold_token_hash:
        raise HTTPException(status_code=403, detail="Invalid hold token")

    # 2. Payment with this reference AND this booking_id? (404)
    payment = session.scalar(
        select(Payment).where(
            Payment.reference == reference,
            Payment.booking_id == booking_id,
        )
    )
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found")

    # Forget what was just read before waiting on Paystack
    session.rollback()

    try:
        data = check_payment(reference)
    except httpx.HTTPError:
        logger.error(
            "paystack_failed",
            extra={"details": {"reference": reference}},
        )
        raise HTTPException(
            status_code=502, detail="Payment provider unavailable, try again"
        )

    if data["status"] == "success":
        settle_payment(reference, data["amount"], session)

    # 3. Fetch the payment again and return its reference and status
    payment = session.scalar(
        select(Payment).where(
            Payment.reference == reference,
            Payment.booking_id == booking_id,
        )
    )
    return {
        "reference": payment.reference,
        "status": payment.status,
    }