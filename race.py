from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import httpx

EVENT_ID = 2
SEAT_A = 16
SEAT_B = 17
URL = f"http://127.0.0.1:8000/events/{EVENT_ID}/bookings"

BUYERS = 20
start_line = Barrier(BUYERS)


def book_seat(number: int) -> int:
    start_line.wait()
    reply = httpx.post(
        URL,
        json={
            "customer_email": f"buyer{number}@example.com",
            "seat_ids": [SEAT_A, SEAT_B]
        },
        timeout=30,
    )
    return reply.status_code


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=BUYERS) as pool:
        results = list(pool.map(book_seat, range(BUYERS)))

    print(Counter(results))