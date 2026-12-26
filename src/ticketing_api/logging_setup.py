import json
import logging
from datetime import datetime, timezone


class JsonFormatter(logging.Formatter):
    def format(self, record):
        line = {
            "time": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "event": record.getMessage(),
        }
        line.update(getattr(record, "details", {}))
        if record.exc_info:
            line["trace"] = self.formatException(record.exc_info)
        return json.dumps(line)


logger = logging.getLogger("ticketing")
logger.setLevel(logging.INFO)
logger.propagate = False

for handler in (logging.StreamHandler(), logging.FileHandler("ticketing.log")):
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)


if __name__ == "__main__":
    logger.info("test_event", extra={"details": {"booking_id": 1}})