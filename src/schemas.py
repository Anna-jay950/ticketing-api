from datetime import datetime
from pydantic import BaseModel


class EventCreate(BaseModel):
    title: str
    venue: str
    starts_at: datetime
    ends_at: datetime | None = None

class SeatCreate(BaseModel):
    seat_number: str
    price: int