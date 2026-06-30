"""
engine/matching_engine.py
─────────────────────────
Core matching algorithm.  Single-threaded by design — all concurrency lives
in the network layer (network/gateway.py) which submits work via an asyncio
Queue to this engine's processing loop.

Matching rules
──────────────
1. Price-Time Priority (FIFO)
   At a given price level, the order that arrived *first* is matched first.
   The DoublyLinkedList head is always the oldest order.

2. Order types
   LIMIT  — Execute only at the specified price or better; otherwise rest.
   MARKET — Execute immediately at the best available price, sweeping
             multiple price levels until filled or the book is empty.

3. Partial fills
   An incoming order of qty 100 that hits a resting order of qty 40:
   → generates a Trade(qty=40)
   → incoming.remaining = 60, continues down the book
   → resting order is fully filled and removed

Complexity
──────────
  process_limit_order  → O(T log N)   T = # price levels swept
  process_market_order → O(T log N)
  cancel_order         → O(1)         delegated to OrderBook._order_map
"""

from __future__ import annotations

import time
import uuid
from typing import Callable, List, Optional

from engine.order import Order, OrderSide, OrderStatus, OrderType, Trade
from engine.order_book import OrderBook, PriceLevel


class MatchingEngine:
    """
    Stateful matching engine wrapping a single OrderBook.

    Usage
    -----
    engine = MatchingEngine()
    trades = engine.submit(order)
    cancelled = engine.cancel("order-uuid-here")
    snapshot = engine.book.get_l2_snapshot()
    """

    def __init__(self, max_price_cents: int = 100_000) -> None:
        self.book = OrderBook(max_price_cents=max_price_cents)

        # Counters for latency profiling
        self.orders_processed: int = 0
        self.trades_generated: int = 0
        self._latencies_ns: List[int] = []   # kept for percentile reporting

        # Optional trade callback (used by network feed broadcaster)
        self.on_trade: Optional[Callable[[Trade], None]] = None
        self.on_order_update: Optional[Callable[[Order], None]] = None

    # ── Public API ────────────────────────────────────────────────────────────

    def submit(self, order: Order) -> List[Trade]:
        """
        Submit an order. Returns a (possibly empty) list of Trades generated.

        This is the hot path — keep it allocation-light.
        """
        t0 = time.time_ns()

        if order.order_type == OrderType.MARKET:
            trades = self._match_market(order)
        else:
            trades = self._match_limit(order)

        self._latencies_ns.append(time.time_ns() - t0)
        self.orders_processed += 1
        self.trades_generated += len(trades)

        # Fire callbacks so the network layer can broadcast
        for trade in trades:
            if self.on_trade:
                self.on_trade(trade)
        if self.on_order_update:
            self.on_order_update(order)

        return trades

    def cancel(self, order_id: str) -> Optional[Order]:
        """Cancel a resting order. O(1). Returns cancelled Order or None."""
        order = self.book.cancel_order(order_id)
        if order and self.on_order_update:
            self.on_order_update(order)
        return order

    # ── Matching core ─────────────────────────────────────────────────────────

    def _match_market(self, order: Order) -> List[Trade]:
        """
        Market order: sweep the book until fully filled or liquidity exhausted.
        If the book runs dry, the remaining quantity is left unfilled and the
        order is marked CANCELLED (no resting).
        """
        trades: List[Trade] = []

        while order.remaining_quantity > 0:
            if order.side == OrderSide.BID:
                level = self.book.peek_best_ask_level()
            else:
                level = self.book.peek_best_bid_level()

            if level is None:
                # No liquidity on the contra side
                if order.filled_quantity == 0:
                    order.status = OrderStatus.REJECTED
                else:
                    order.status = OrderStatus.PARTIALLY_FILLED
                break

            trades.extend(self._fill_against_level(order, level))

        if order.remaining_quantity == 0:
            order.status = OrderStatus.FILLED

        return trades

    def _match_limit(self, order: Order) -> List[Trade]:
        """
        Limit order: fill as much as possible at the specified price or better;
        rest any unfilled quantity in the book.
        """
        trades: List[Trade] = []

        while order.remaining_quantity > 0:
            if order.side == OrderSide.BID:
                best_ask = self.book.best_ask()
                # A buy limit crosses if best ask ≤ our bid price
                if best_ask is None or order.price < best_ask:
                    # No match → rest in the book
                    self.book.add_limit_order(order)
                    if order.filled_quantity > 0:
                        order.status = OrderStatus.PARTIALLY_FILLED
                    break
                level = self.book.peek_best_ask_level()
            else:
                best_bid = self.book.best_bid()
                # A sell limit crosses if best bid ≥ our ask price
                if best_bid is None or order.price > best_bid:
                    self.book.add_limit_order(order)
                    if order.filled_quantity > 0:
                        order.status = OrderStatus.PARTIALLY_FILLED
                    break
                level = self.book.peek_best_bid_level()

            if level is None:
                self.book.add_limit_order(order)
                break

            trades.extend(self._fill_against_level(order, level))

        if order.remaining_quantity == 0:
            order.status = OrderStatus.FILLED

        return trades

    def _fill_against_level(
        self,
        incoming: Order,
        level: PriceLevel,
    ) -> List[Trade]:
        """
        Fill *incoming* against resting orders in *level* (FIFO).

        Generates one Trade per resting order touched.  Handles partial fills:
        if the resting order is larger than the incoming remainder, the resting
        order stays in the book with a reduced quantity.
        """
        trades: List[Trade] = []
        fill_price = level.price
        resting_side = (
            OrderSide.ASK if incoming.side == OrderSide.BID else OrderSide.BID
        )

        while incoming.remaining_quantity > 0 and level.orders:
            resting_node = level.orders._head    # peek without popping
            resting      = resting_node.data

            if not resting.is_active:
                # Should not happen in normal operation, but guard anyway
                level.orders.popleft()
                continue

            fill_qty = min(incoming.remaining_quantity, resting.remaining_quantity)

            # ── Execute fill ──────────────────────────────────────────────────
            incoming.filled_quantity += fill_qty
            resting.filled_quantity  += fill_qty
            level.total_volume       -= fill_qty

            # Fenwick update — track the resting side's volume change
            self.book.record_fill(resting, fill_qty, fill_price, resting_side)

            # ── Trade record ──────────────────────────────────────────────────
            trade = Trade(
                trade_id=str(uuid.uuid4()),
                buy_order_id=(
                    incoming.order_id
                    if incoming.side == OrderSide.BID
                    else resting.order_id
                ),
                sell_order_id=(
                    resting.order_id
                    if incoming.side == OrderSide.BID
                    else incoming.order_id
                ),
                price=fill_price,
                quantity=fill_qty,
            )
            trades.append(trade)

            # ── Status updates ────────────────────────────────────────────────
            if resting.remaining_quantity == 0:
                resting.status = OrderStatus.FILLED
                # Remove resting order from the level (it is fully filled)
                self.book.remove_filled_order_from_level(
                    resting_node, level, resting_side
                )
                if self.on_order_update:
                    self.on_order_update(resting)
            else:
                resting.status = OrderStatus.PARTIALLY_FILLED
                # Resting order stays; incoming is now exhausted (loop exits)

        return trades

    # ── Diagnostics ───────────────────────────────────────────────────────────

    def latency_percentiles(self) -> dict:
        """Return p50/p90/p99/p999 latency in microseconds."""
        if not self._latencies_ns:
            return {}
        s = sorted(self._latencies_ns)
        n = len(s)

        def pct(p: float) -> float:
            return s[min(int(n * p / 100), n - 1)] / 1_000  # ns → µs

        return {
            "count":    n,
            "p50_us":   pct(50),
            "p90_us":   pct(90),
            "p99_us":   pct(99),
            "p999_us":  pct(99.9),
            "min_us":   s[0] / 1_000,
            "max_us":   s[-1] / 1_000,
        }

    def reset_latency_stats(self) -> None:
        self._latencies_ns.clear()

    def __repr__(self) -> str:
        return (
            f"MatchingEngine(processed={self.orders_processed}, "
            f"trades={self.trades_generated}, "
            f"book={self.book!r})"
        )
