import json
import logging
import sys
from datetime import UTC, datetime

APP_VERSION = "2.1"
logger = logging.getLogger("raizbeauty.operations")
if not logger.handlers:
    logger.addHandler(logging.StreamHandler(sys.stdout))
    logger.setLevel(logging.INFO)
    logger.propagate = False


def operation_log(event, *, level=logging.INFO, **fields):
    logger.log(
        level,
        json.dumps(
            {
                "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
                "event": event,
                **fields,
            }
        ),
    )
