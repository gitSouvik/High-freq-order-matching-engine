"""
engine/order.py
───────────────
Core data types for the HFT Order Matching Engine.

All prices are stored in integer cents to avoid floating-point arithmetic
errors (a critical requirement for financial systems).
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


# ─────────────────────────── Enumerations ────────────────────────────────────

class OrderSide(str, Enum):
    BID = "BID"   # Buy side
    ASK = "ASK"   # Sell side


class OrderType(str, Enum):
    MARKET = "MARKET"   # Execute immediately at best available price
    LIMIT  = "LIMIT"    # Execute only at specified price or better


class OrderStatus(str, Enum):
    OPEN              = "OPEN"
    PARTIALLY_FILLED  = "PARTIALLY_FILLED"
    FILLED            = "FILLED"
    CANCELLED         = "CANCELLED"
    REJECTED          = "REJECTED"


# ─────────────────────────── Order ───────────────────────────────────────────

@dataclass
class Order:
    """
    Represents a single order submitted to the matching engine.

    Attributes
    ----------
    order_id      : Globally unique order identifier.
    side          : BID (buy) or ASK (sell).
    order_type    : LIMIT or MARKET.
    quantity      : Total shares / contracts requested.
    price         : Price in *cents*. None for MARKET orders.
    filled_quantity: How many units have been matched so far.
    status        : Current lifecycle state.
    timestamp_ns  : Submission time (nanoseconds since epoch). Used for
                    price-time priority (FIFO) tie-breaking.
    trader_id     : Optional trader identifier for routing notifications.
    """

    order_id:        str
    side:            OrderSide
    order_type:      OrderType
    quantity:        int
    price:           Optional[int] = None          # cents; None → MARKET
    filled_quantity: int           = 0
    status:          OrderStatus   = OrderStatus.OPEN
    timestamp_ns:    int           = field(default_factory=time.time_ns)
    trader_id:       Optional[str] = None

    # ── Validation ──────────────────────────────────────────────────────────

    def __post_init__(self) -> None:
        if self.order_type == OrderType.LIMIT and self.price is None:
            raise ValueError("LIMIT orders must specify a price.")
        if self.order_type == OrderType.MARKET and self.price is not None:
            raise ValueError("MARKET orders must not specify a price.")
        if self.quantity <= 0:
            raise ValueError(f"quantity must be > 0, got {self.quantity}.")
        if self.price is not None and self.price <= 0:
            raise ValueError(f"price must be > 0 cents, got {self.price}.")

    # ── Derived properties ───────────────────────────────────────────────────

    @property
    def remaining_quantity(self) -> int:
        return self.quantity - self.filled_quantity

    @property
    def is_active(self) -> bool:
        return self.status in (OrderStatus.OPEN, OrderStatus.PARTIALLY_FILLED)

    @property
    def price_display(self) -> str:
        return f"${self.price / 100:.2f}" if self.price is not None else "MKT"

    # ── Serialisation ────────────────────────────────────────────────────────

    def to_dict(self) -> dict:
        return {
            "order_id":        self.order_id,
            "side":            self.side.value,
            "order_type":      self.order_type.value,
            "price":           self.price,
            "price_display":   self.price_display,
            "quantity":        self.quantity,
            "filled_quantity": self.filled_quantity,
            "remaining":       self.remaining_quantity,
            "status":          self.status.value,
            "timestamp_ns":    self.timestamp_ns,
            "trader_id":       self.trader_id,
        }

    @classmethod
    def new_limit(
        cls,
        side:      OrderSide,
        price:     int,
        quantity:  int,
        trader_id: Optional[str] = None,
    ) -> "Order":
        return cls(
            order_id=str(uuid.uuid4()),
            side=side,
            order_type=OrderType.LIMIT,
            price=price,
            quantity=quantity,
            trader_id=trader_id,
        )

    @classmethod
    def new_market(
        cls,
        side:      OrderSide,
        quantity:  int,
        trader_id: Optional[str] = None,
    ) -> "Order":
        return cls(
            order_id=str(uuid.uuid4()),
            side=side,
            order_type=OrderType.MARKET,
            quantity=quantity,
            trader_id=trader_id,
        )


# ─────────────────────────── Trade ───────────────────────────────────────────

@dataclass
class Trade:
    """
    A matched trade — produced whenever two orders cross.

    Attributes
    ----------
    trade_id      : Globally unique trade identifier.
    buy_order_id  : The aggressor or resting buy-side order.
    sell_order_id : The aggressor or resting sell-side order.
    price         : Execution price in *cents*.
    quantity      : Units exchanged.
    timestamp_ns  : Nanosecond epoch timestamp of the match.
    """

    trade_id:      str
    buy_order_id:  str
    sell_order_id: str
    price:         int             # cents
    quantity:      int
    timestamp_ns:  int = field(default_factory=time.time_ns)

    @property
    def price_display(self) -> str:
        return f"${self.price / 100:.2f}"

    def to_dict(self) -> dict:
        return {
            "trade_id":      self.trade_id,
            "buy_order_id":  self.buy_order_id,
            "sell_order_id": self.sell_order_id,
            "price":         self.price,
            "price_display": self.price_display,
            "quantity":      self.quantity,
            "timestamp_ns":  self.timestamp_ns,
        }
