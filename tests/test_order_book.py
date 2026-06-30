"""tests/test_order_book.py — Unit tests for OrderBook."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from engine.order import Order, OrderSide, OrderStatus, OrderType
from engine.order_book import OrderBook, PriceLevel


def _limit(side: OrderSide, price: int, qty: int, oid: str = None) -> Order:
    import uuid
    return Order(
        order_id=oid or str(uuid.uuid4()),
        side=side,
        order_type=OrderType.LIMIT,
        price=price,
        quantity=qty,
    )


class TestOrderBook:
    def setup_method(self):
        self.book = OrderBook(max_price_cents=50_000)

    # ── Best bid / ask ────────────────────────────────────────────────────────

    def test_empty_book(self):
        assert self.book.best_bid() is None
        assert self.book.best_ask() is None
        assert self.book.spread() is None

    def test_single_bid(self):
        self.book.add_limit_order(_limit(OrderSide.BID, 10_000, 100))
        assert self.book.best_bid() == 10_000
        assert self.book.best_ask() is None

    def test_single_ask(self):
        self.book.add_limit_order(_limit(OrderSide.ASK, 10_100, 50))
        assert self.book.best_ask() == 10_100
        assert self.book.best_bid() is None

    def test_best_bid_is_highest(self):
        self.book.add_limit_order(_limit(OrderSide.BID, 9_900, 10))
        self.book.add_limit_order(_limit(OrderSide.BID, 10_000, 10))
        self.book.add_limit_order(_limit(OrderSide.BID, 9_950, 10))
        assert self.book.best_bid() == 10_000

    def test_best_ask_is_lowest(self):
        self.book.add_limit_order(_limit(OrderSide.ASK, 10_200, 10))
        self.book.add_limit_order(_limit(OrderSide.ASK, 10_100, 10))
        self.book.add_limit_order(_limit(OrderSide.ASK, 10_300, 10))
        assert self.book.best_ask() == 10_100

    def test_spread(self):
        self.book.add_limit_order(_limit(OrderSide.BID, 10_000, 10))
        self.book.add_limit_order(_limit(OrderSide.ASK, 10_100, 10))
        assert self.book.spread() == 100

    # ── Cancel O(1) ───────────────────────────────────────────────────────────

    def test_cancel_existing_order(self):
        o = _limit(OrderSide.BID, 10_000, 100, "order-1")
        self.book.add_limit_order(o)
        result = self.book.cancel_order("order-1")
        assert result is not None
        assert result.status == OrderStatus.CANCELLED
        assert self.book.best_bid() is None

    def test_cancel_nonexistent_order(self):
        result = self.book.cancel_order("does-not-exist")
        assert result is None

    def test_cancel_removes_empty_price_level(self):
        o = _limit(OrderSide.BID, 10_000, 100, "only-order")
        self.book.add_limit_order(o)
        self.book.cancel_order("only-order")
        # Price level should be cleaned up
        assert 10_000 not in self.book._bid_levels
        assert self.book.best_bid() is None

    def test_cancel_partial_level(self):
        """Cancelling one order at a price level should leave others intact."""
        o1 = _limit(OrderSide.ASK, 10_100, 50, "ask-1")
        o2 = _limit(OrderSide.ASK, 10_100, 75, "ask-2")
        self.book.add_limit_order(o1)
        self.book.add_limit_order(o2)
        self.book.cancel_order("ask-1")
        assert self.book.best_ask() == 10_100
        level = self.book.peek_best_ask_level()
        assert level.total_volume == 75

    def test_cancel_updates_best_bid_after_top_level_removed(self):
        self.book.add_limit_order(_limit(OrderSide.BID, 10_000, 10, "top"))
        self.book.add_limit_order(_limit(OrderSide.BID, 9_900, 10, "second"))
        self.book.cancel_order("top")
        assert self.book.best_bid() == 9_900

    # ── Fenwick tree / volume queries ─────────────────────────────────────────

    def test_volume_between(self):
        self.book.add_limit_order(_limit(OrderSide.BID, 9_800, 100))
        self.book.add_limit_order(_limit(OrderSide.BID, 9_900, 200))
        self.book.add_limit_order(_limit(OrderSide.BID, 10_000, 300))
        total = self.book.volume_between(9_800, 10_000, OrderSide.BID)
        assert total == 600

    def test_volume_between_after_cancel(self):
        o = _limit(OrderSide.BID, 9_900, 200, "cancel-me")
        self.book.add_limit_order(_limit(OrderSide.BID, 9_800, 100))
        self.book.add_limit_order(o)
        self.book.cancel_order("cancel-me")
        total = self.book.volume_between(9_800, 10_000, OrderSide.BID)
        assert total == 100

    # ── L2 snapshot ───────────────────────────────────────────────────────────

    def test_l2_snapshot_structure(self):
        self.book.add_limit_order(_limit(OrderSide.BID, 10_000, 100))
        self.book.add_limit_order(_limit(OrderSide.BID, 9_900,  50))
        self.book.add_limit_order(_limit(OrderSide.ASK, 10_100, 75))
        snap = self.book.get_l2_snapshot(depth=5)
        assert "bids" in snap and "asks" in snap
        assert snap["bids"][0]["price"] == 10_000   # best bid first
        assert snap["asks"][0]["price"] == 10_100   # best ask first
        assert snap["best_bid"] == 10_000
        assert snap["best_ask"] == 10_100

    def test_l2_snapshot_volume(self):
        self.book.add_limit_order(_limit(OrderSide.BID, 10_000, 100))
        self.book.add_limit_order(_limit(OrderSide.BID, 10_000, 200))
        snap = self.book.get_l2_snapshot()
        assert snap["bids"][0]["volume"] == 300

    # ── FIFO ordering ─────────────────────────────────────────────────────────

    def test_fifo_order_within_price_level(self):
        """Orders at the same price must be queued head-to-tail in arrival order."""
        o1 = _limit(OrderSide.BID, 10_000, 10, "first")
        o2 = _limit(OrderSide.BID, 10_000, 20, "second")
        o3 = _limit(OrderSide.BID, 10_000, 30, "third")
        self.book.add_limit_order(o1)
        self.book.add_limit_order(o2)
        self.book.add_limit_order(o3)
        level = self.book.peek_best_bid_level()
        items = list(level.orders)
        assert [o.order_id for o in items] == ["first", "second", "third"]

    # ── Order count ───────────────────────────────────────────────────────────

    def test_order_count_tracks_adds_and_cancels(self):
        o1 = _limit(OrderSide.BID, 10_000, 10, "o1")
        o2 = _limit(OrderSide.ASK, 10_100, 10, "o2")
        self.book.add_limit_order(o1)
        self.book.add_limit_order(o2)
        assert self.book.order_count() == 2
        self.book.cancel_order("o1")
        assert self.book.order_count() == 1
