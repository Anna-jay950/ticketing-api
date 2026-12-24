from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from ticketing_api import models
from ticketing_api.database import Base, engine, get_session
from ticketing_api.models import Event, Seat
from schemas import EventCreate, SeatCreate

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
    session.commit()
    session.refresh(seat)
    return seat

@app.get("/events/{event_id}/seats")
def list_seats(event_id: int, session: Session = Depends(get_session)):
    event = session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")

    query = select(Seat).where(Seat.event_id == event_id).order_by(Seat.seat_number)

    return session.scalars(query).all()