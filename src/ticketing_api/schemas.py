from datetime import datetime
from pydantic import BaseModel, Field


class EventCreate(BaseModel):
    title: str
    venue: str
    starts_at: datetime
    ends_at: datetime | None = None

class SeatCreate(BaseModel):
    seat_number: str
    price: int = Field(gt=0, description="Price must be greater than 0")

class BookingCreate(BaseModel):
    customer_email: str
    seat_ids: list[int] = Field(min_length = 1, max_length=6, description="At least one seat must be selected")