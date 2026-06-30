"""
network/protocol.py
───────────────────
JSON message schemas for the WebSocket gateway.

All messages are JSON objects with a top-level "type" string field.

Client → Engine
───────────────
  NEW_ORDER    Submit a new order.
  CANCEL_ORDER Cancel a resting order by ID.
  SUBSCRIBE    Subscribe to a broadcast channel.
  PING         Heartbeat.

Engine → Client
───────────────
  ORDER_ACK       Acknowledgement of order receipt.
  ORDER_UPDATE    Status change on one of the client's orders.
  TRADE           A matched trade (both parties receive this).
  L2_SNAPSHOT     Top-N bid/ask levels (broadcast to market_data subscribers).
  METRICS         Throughput / latency stats.
  ERROR           Error response.
  PONG            Heartbeat reply.
"""

from __future__ import annotations

import json
import time
from typing import Any, Dict, List, Optional


# ── Inbound (client → engine) ─────────────────────────────────────────────────

class MsgType:
    # Inbound
    NEW_ORDER    = "NEW_ORDER"
    CANCEL_ORDER = "CANCEL_ORDER"
    SUBSCRIBE    = "SUBSCRIBE"
    PING         = "PING"

    # Outbound
    ORDER_ACK    = "ORDER_ACK"
    ORDER_UPDATE = "ORDER_UPDATE"
    TRADE        = "TRADE"
    L2_SNAPSHOT  = "L2_SNAPSHOT"
    METRICS      = "METRICS"
    ERROR        = "ERROR"
    PONG         = "PONG"


def parse_message(raw: str) -> Dict[str, Any]:
    """Parse a raw JSON string into a message dict. Raises ValueError on bad JSON."""
    try:
        msg = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON: {exc}") from exc
    if "type" not in msg:
        raise ValueError("Message missing required 'type' field")
    return msg


# ── Outbound builders ─────────────────────────────────────────────────────────

def order_ack(order_dict: dict) -> str:
    return json.dumps({"type": MsgType.ORDER_ACK, "order": order_dict})


def order_update(order_dict: dict) -> str:
    return json.dumps({"type": MsgType.ORDER_UPDATE, "order": order_dict})


def trade_msg(trade_dict: dict) -> str:
    return json.dumps({"type": MsgType.TRADE, "trade": trade_dict})


def l2_snapshot_msg(snapshot: dict, timestamp_ns: Optional[int] = None) -> str:
    return json.dumps({
        "type":         MsgType.L2_SNAPSHOT,
        "timestamp_ns": timestamp_ns or time.time_ns(),
        **snapshot,
    })


def metrics_msg(metrics: dict) -> str:
    return json.dumps({"type": MsgType.METRICS, **metrics})


def error_msg(code: str, detail: str) -> str:
    return json.dumps({
        "type":   MsgType.ERROR,
        "code":   code,
        "detail": detail,
    })


def pong_msg() -> str:
    return json.dumps({"type": MsgType.PONG, "timestamp_ns": time.time_ns()})
