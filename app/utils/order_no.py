from __future__ import annotations

import time
import uuid
from datetime import datetime


def generate_order_no(prefix: str = "PAY") -> str:
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    random_str = uuid.uuid4().hex[:8].upper()
    return f"{prefix}{timestamp}{random_str}"


def generate_flow_no(prefix: str = "FLW") -> str:
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    random_str = uuid.uuid4().hex[:10].upper()
    return f"{prefix}{timestamp}{random_str}"


def generate_request_id() -> str:
    return f"REQ{int(time.time() * 1000)}{uuid.uuid4().hex[:12].upper()}"
