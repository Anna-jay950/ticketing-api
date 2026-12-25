import hashlib
import secrets
from datetime import datetime, timezone, timedelta
from ticketing_api.holds import HOLD_SECONDS, hold_seats
from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from ticketing_api import models
from ticketing_api.database import Base, engine, get_session
from ticketing_api.models import Booking, BookingSeat, Event, Seat
from ticketing_api.schemas import BookingCreate, EventCreate, SeatCreate
from sqlalchemy.exc import IntegrityError

app = FastAPI()

Base.metadata.create_all(engine)


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/events")
def list_events(session: Session = Depends(get_session)):
    return session.scalars(select(Event)).all()


@app.post("/events", status_code=201)
def create_event(data: EventCreate, session: Session = Depends(get_session)):
    event = Event(**data.model_dump())
    session.add(event)
    session.commit()
    session.refresh(event)
    return event


@app.post("/events/{event_id}/seats", status_code=201)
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
        raise HTTPException(
            status_code=409, detail="One or more seats are already booked"
        )

    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=HOLD_SECONDS)

    if not hold_seats([seat.id for seat in seats], token):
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

    return {
        "booking_id": booking.id,
        "status": booking.status,
        "total_amount": booking.total_amount,
        "expires_at": booking.expires_at,
        "hold_token": token,
    }