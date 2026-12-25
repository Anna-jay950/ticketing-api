from ticketing_api.redis_client import redis_client

HOLD_SECONDS = 300


def hold_seats(seat_ids: list[int], token: str) -> bool:
    held: list[str] = []

    for seat_id in seat_ids:
        key = f"hold:seat:{seat_id}"
        acquired = redis_client.set(key, token, nx=True, ex=HOLD_SECONDS)

        if acquired:
            held.append(key)
        else:
            for held_key in held:
                redis_client.delete(held_key)
            return False

    return True
