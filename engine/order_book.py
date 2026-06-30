"""
engine/order_book.py
────────────────────
In-memory limit order book — the central data structure of the engine.

Data-structure map
──────────────────

┌─────────────────────────────────────────────────────────────────────────┐
│                          ORDER BOOK                                     │
│                                                                         │
│  BID side (buy)                      ASK side (sell)                   │
│  ─────────────────                   ──────────────────                 │
│  _bids_heap  ← max-heap              _asks_heap  ← min-heap            │
│  (-price, seq)                       (price, seq)                       │
│        │ best bid O(1)                     │ best ask O(1)             │
│        ▼                                   ▼                           │
│  _bid_levels[price] ─► PriceLevel    _ask_levels[price] ─► PriceLevel  │
│     .orders ─► DoublyLinkedList         .orders ─► DoublyLinkedList    │
│     (FIFO queue of Orders)              (FIFO queue of Orders)         │
│        │                                                               │
│        ▼ O(1) node pointer via _order_map                              │
│  _order_map[order_id] = (DLLNode, price, side)                        │
│        │ → O(1) cancellation                                           │
│                                                                         │
│  _bid_fenwick  ← Fenwick Tree for bid volume range queries             │
│  _ask_fenwick  ← Fenwick Tree for ask volume range queries             │
└─────────────────────────────────────────────────────────────────────────┘

Complexity Summary
──────────────────
  best_bid / best_ask           O(1)  amortised
  add_limit_order               O(log N)
  cancel_order                  O(1)
  volume range query            O(log N)
  L2 snapshot (top K levels)   O(K log N)
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from engine.dll import DoublyLinkedList, DLLNode
from engine.fenwick import FenwickTree
from engine.order import Order, OrderSide, OrderStatus


# ─────────────────────────── Price Level ─────────────────────────────────────

@dataclass
class PriceLevel:
    """
    All resting limit orders at a single price point.

    Maintains a DoublyLinkedList of Orders in arrival order (FIFO priority).
    The total_volume counter is kept current so callers never need to sum
    remaining quantities across all orders.
    """

    price: int                                                # cents
    orders: DoublyLinkedList[Order] = field(
        default_factory=DoublyLinkedList
    )
    total_volume: int = 0

    def add_order(self, order: Order) -> DLLNode[Order]:
        """Append order to tail and update volume. Returns its DLL node."""
        node = self.orders.append(order)
        self.total_volume += order.remaining_quantity
        return node

    def deduct_volume(self, qty: int) -> None:
        self.total_volume -= qty

    def __bool__(self) -> bool:
        return bool(self.orders)

    def __repr__(self) -> str:
        return (
            f"PriceLevel(price={self.price}, "
            f"orders={len(self.orders)}, volume={self.total_volume})"
        )


# ─────────────────────────── Order Book ──────────────────────────────────────

class OrderBook:
    """
    In-memory limit order book for a single trading instrument.

    Public interface
    ────────────────
    add_limit_order(order)  → DLLNode
    cancel_order(order_id)  → Order | None
    best_bid()              → int | None   (price in cents)
    best_ask()              → int | None   (price in cents)
    peek_best_bid_level()   → PriceLevel | None
    peek_best_ask_level()   → PriceLevel | None
    volume_between(lo, hi, side) → int
    get_l2_snapshot(depth)  → dict
    """

    def __init__(self, max_price_cents: int = 100_000) -> None:
        # ── Heaps (lazy-deletion) ────────────────────────────────────────────
        # Bids: max-heap simulated by storing (-price, seq)
        # Asks: min-heap storing (price, seq)
        self._bids_heap: List[Tuple[int, int]] = []
        self._asks_heap: List[Tuple[int, int]] = []

        # ── Price levels ─────────────────────────────────────────────────────
        self._bid_levels: Dict[int, PriceLevel] = {}
        self._ask_levels: Dict[int, PriceLevel] = {}

        # ── Heap validity tracking (price → sequence at last heap push) ──────
        # Enables lazy deletion: a heap entry is "stale" if its seq doesn't
        # match the current sequence for that price.
        self._bid_seq: Dict[int, int] = {}
        self._ask_seq: Dict[int, int] = {}
        self._seq_counter: int = 0

        # ── O(1) cancellation map ────────────────────────────────────────────
        # order_id → (DLLNode, price_cents, side)
        self._order_map: Dict[str, Tuple[DLLNode[Order], int, OrderSide]] = {}

        # ── Fenwick trees for volume range queries ────────────────────────────
        self._bid_fenwick: FenwickTree = FenwickTree(max_price_cents)
        self._ask_fenwick: FenwickTree = FenwickTree(max_price_cents)

        # ── Statistics ────────────────────────────────────────────────────────
        self.total_orders_added:    int = 0
        self.total_orders_cancelled: int = 0
        self.total_trades:          int = 0

    # ── Internal helpers ──────────────────────────────────────────────────────

    def _next_seq(self) -> int:
        self._seq_counter += 1
        return self._seq_counter

    def _clean_bid_heap(self) -> None:
        """Pop stale entries from the top of the bid heap."""
        while self._bids_heap:
            neg_price, seq = self._bids_heap[0]
            price = -neg_price
            if self._bid_seq.get(price) == seq:
                break   # top is valid
            heapq.heappop(self._bids_heap)

    def _clean_ask_heap(self) -> None:
        """Pop stale entries from the top of the ask heap."""
        while self._asks_heap:
            price, seq = self._asks_heap[0]
            if self._ask_seq.get(price) == seq:
                break
            heapq.heappop(self._asks_heap)

    def _create_bid_level(self, price: int) -> PriceLevel:
        seq = self._next_seq()
        heapq.heappush(self._bids_heap, (-price, seq))
        self._bid_seq[price] = seq
        level = PriceLevel(price)
        self._bid_levels[price] = level
        return level

    def _create_ask_level(self, price: int) -> PriceLevel:
        seq = self._next_seq()
        heapq.heappush(self._asks_heap, (price, seq))
        self._ask_seq[price] = seq
        level = PriceLevel(price)
        self._ask_levels[price] = level
        return level

    def _remove_bid_level(self, price: int) -> None:
        del self._bid_levels[price]
        del self._bid_seq[price]
        # Heap entry invalidated by removing from _bid_seq (lazy deletion)

    def _remove_ask_level(self, price: int) -> None:
        del self._ask_levels[price]
        del self._ask_seq[price]

    # ── Public write API ──────────────────────────────────────────────────────

    def add_limit_order(self, order: Order) -> DLLNode[Order]:
        """
        Insert a resting limit order into the book. O(log N).

        Returns the DLLNode — the engine stores this for O(1) cancellation.
        """
        price = order.price
        side  = order.side

        if side == OrderSide.BID:
            level = self._bid_levels.get(price)
            if level is None:
                level = self._create_bid_level(price)
            fenwick = self._bid_fenwick
        else:
            level = self._ask_levels.get(price)
            if level is None:
                level = self._create_ask_level(price)
            fenwick = self._ask_fenwick

        node = level.add_order(order)
        fenwick.update(price, order.remaining_quantity)
        self._order_map[order.order_id] = (node, price, side)
        self.total_orders_added += 1
        return node

    def cancel_order(self, order_id: str) -> Optional[Order]:
        """
        Cancel a resting order. O(1).

        Looks up the order's DLLNode directly from _order_map, unlinks it
        from its price-level DLL, updates the Fenwick tree, and removes the
        price level if it becomes empty.

        Returns the cancelled Order, or None if the order_id is unknown / the
        order is no longer active.
        """
        entry = self._order_map.pop(order_id, None)
        if entry is None:
            return None

        node, price, side = entry
        order = node.data
        if not order.is_active:
            return None          # already fully filled or cancelled

        if side == OrderSide.BID:
            levels  = self._bid_levels
            fenwick = self._bid_fenwick
            remove_level = self._remove_bid_level
        else:
            levels  = self._ask_levels
            fenwick = self._ask_fenwick
            remove_level = self._remove_ask_level

        level = levels[price]
        level.orders.remove(node)
        level.total_volume -= order.remaining_quantity
        fenwick.update(price, -order.remaining_quantity)

        if not level:
            remove_level(price)

        order.status = OrderStatus.CANCELLED
        self.total_orders_cancelled += 1
        return order

    def record_fill(
        self,
        order: Order,
        fill_qty: int,
        price: int,
        side: OrderSide,
    ) -> None:
        """
        Update internal Fenwick tree and level volume after a partial/full fill.

        Called by MatchingEngine — not by external code.
        """
        fenwick = self._ask_fenwick if side == OrderSide.ASK else self._bid_fenwick
        fenwick.update(price, -fill_qty)

    def remove_filled_order_from_level(
        self,
        node: DLLNode[Order],
        level: PriceLevel,
        side: OrderSide,
    ) -> None:
        """Remove a fully-filled resting order from its price level."""
        order = node.data
        level.orders.remove(node)
        self._order_map.pop(order.order_id, None)
        if not level:
            if side == OrderSide.BID:
                self._remove_bid_level(level.price)
            else:
                self._remove_ask_level(level.price)

    # ── Public read API ───────────────────────────────────────────────────────

    def best_bid(self) -> Optional[int]:
        """Best bid price in cents. O(1) amortised."""
        self._clean_bid_heap()
        return -self._bids_heap[0][0] if self._bids_heap else None

    def best_ask(self) -> Optional[int]:
        """Best ask price in cents. O(1) amortised."""
        self._clean_ask_heap()
        return self._asks_heap[0][0] if self._asks_heap else None

    def spread(self) -> Optional[int]:
        """Bid-ask spread in cents, or None if one side is empty."""
        b, a = self.best_bid(), self.best_ask()
        return (a - b) if (b is not None and a is not None) else None

    def peek_best_bid_level(self) -> Optional[PriceLevel]:
        price = self.best_bid()
        return self._bid_levels.get(price) if price is not None else None

    def peek_best_ask_level(self) -> Optional[PriceLevel]:
        price = self.best_ask()
        return self._ask_levels.get(price) if price is not None else None

    def volume_between(
        self,
        lo_cents: int,
        hi_cents: int,
        side: OrderSide,
    ) -> int:
        """
        Total resting volume in the price range [lo_cents, hi_cents]. O(log N).

        Use this to answer "how deep is the book between $100 and $105?"
        """
        fenwick = self._bid_fenwick if side == OrderSide.BID else self._ask_fenwick
        return fenwick.range_sum(lo_cents, hi_cents)

    def get_l2_snapshot(self, depth: int = 10) -> dict:
        """
        Return the top-*depth* bid and ask levels for broadcasting.

        Each entry is a [price_cents, volume] pair sorted best-first.
        """
        # Collect bid levels (best = highest price first)
        bid_items = sorted(self._bid_levels.values(), key=lambda l: -l.price)
        ask_items = sorted(self._ask_levels.values(), key=lambda l:  l.price)

        bids = [
            {"price": lv.price, "volume": lv.total_volume, "orders": len(lv.orders)}
            for lv in bid_items[:depth]
        ]
        asks = [
            {"price": lv.price, "volume": lv.total_volume, "orders": len(lv.orders)}
            for lv in ask_items[:depth]
        ]

        return {
            "bids":     bids,
            "asks":     asks,
            "best_bid": self.best_bid(),
            "best_ask": self.best_ask(),
            "spread":   self.spread(),
        }

    def order_count(self) -> int:
        return len(self._order_map)

    def __repr__(self) -> str:
        return (
            f"OrderBook(bids={len(self._bid_levels)} levels, "
            f"asks={len(self._ask_levels)} levels, "
            f"live_orders={self.order_count()})"
        )
