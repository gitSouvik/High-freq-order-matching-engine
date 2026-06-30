"""tests/test_matching_engine.py — Tests for MatchingEngine matching logic."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from engine.matching_engine import MatchingEngine
from engine.order import Order, OrderSide, OrderStatus, OrderType


def _limit(side, price, qty, oid=None):
    import uuid
    return Order(
        order_id=oid or str(uuid.uuid4()),
        side=side, order_type=OrderType.LIMIT,
        price=price, quantity=qty,
    )

def _market(side, qty, oid=None):
    import uuid
    return Order(
        order_id=oid or str(uuid.uuid4()),
        side=side, order_type=OrderType.MARKET, quantity=qty,
    )


class TestMatchingEngineLimit:
    def setup_method(self):
        self.engine = MatchingEngine(max_price_cents=50_000)

    def test_limit_no_match_rests(self):
        o = _limit(OrderSide.BID, 10_000, 100)
        trades = self.engine.submit(o)
        assert trades == []
        assert o.status == OrderStatus.OPEN
        assert self.engine.book.order_count() == 1

    def test_limit_exact_match(self):
        ask = _limit(OrderSide.ASK, 10_000, 100, "ask")
        self.engine.submit(ask)
        bid = _limit(OrderSide.BID, 10_000, 100, "bid")
        trades = self.engine.submit(bid)
        assert len(trades) == 1
        t = trades[0]
        assert t.price == 10_000
        assert t.quantity == 100
        assert t.buy_order_id == "bid"
        assert t.sell_order_id == "ask"
        assert bid.status == OrderStatus.FILLED
        assert ask.status == OrderStatus.FILLED

    def test_limit_partial_fill_incoming(self):
        """Incoming bid 100 hits resting ask 40 → trade(40), bid rests with 60."""
        ask = _limit(OrderSide.ASK, 10_000, 40, "ask-small")
        self.engine.submit(ask)
        bid = _limit(OrderSide.BID, 10_000, 100, "bid-large")
        trades = self.engine.submit(bid)
        assert len(trades) == 1
        assert trades[0].quantity == 40
        assert ask.status == OrderStatus.FILLED
        assert bid.status == OrderStatus.PARTIALLY_FILLED
        # Remaining 60 should be resting in book
        assert self.engine.book.best_bid() == 10_000
        level = self.engine.book.peek_best_bid_level()
        assert level.total_volume == 60

    def test_limit_partial_fill_resting(self):
        """Resting ask 200, incoming bid 75 → trade(75), ask stays with 125."""
        ask = _limit(OrderSide.ASK, 10_000, 200, "big-ask")
        self.engine.submit(ask)
        bid = _limit(OrderSide.BID, 10_000, 75, "small-bid")
        trades = self.engine.submit(bid)
        assert len(trades) == 1
        assert trades[0].quantity == 75
        assert bid.status == OrderStatus.FILLED
        assert ask.status == OrderStatus.PARTIALLY_FILLED
        assert ask.remaining_quantity == 125

    def test_limit_no_cross_bid_below_ask(self):
        ask = _limit(OrderSide.ASK, 10_100, 100)
        bid = _limit(OrderSide.BID, 9_900,  100)
        self.engine.submit(ask)
        trades = self.engine.submit(bid)
        assert trades == []
        assert self.engine.book.order_count() == 2

    def test_limit_sweep_multiple_levels(self):
        """Aggressive bid sweeps through 3 ask price levels."""
        self.engine.submit(_limit(OrderSide.ASK, 10_000, 50, "a1"))
        self.engine.submit(_limit(OrderSide.ASK, 10_100, 50, "a2"))
        self.engine.submit(_limit(OrderSide.ASK, 10_200, 50, "a3"))
        big_bid = _limit(OrderSide.BID, 10_500, 200, "sweep")
        trades = self.engine.submit(big_bid)
        assert len(trades) == 3
        assert sum(t.quantity for t in trades) == 150
        # 50 remains resting at $105.00
        assert big_bid.status == OrderStatus.PARTIALLY_FILLED
        assert big_bid.remaining_quantity == 50

    def test_price_time_priority_fifo(self):
        """Two resting asks at same price: first-in-time is filled first."""
        ask1 = _limit(OrderSide.ASK, 10_000, 100, "first")
        ask2 = _limit(OrderSide.ASK, 10_000, 100, "second")
        self.engine.submit(ask1)
        self.engine.submit(ask2)
        # Bid that fills exactly one
        bid = _limit(OrderSide.BID, 10_000, 100, "bid")
        trades = self.engine.submit(bid)
        assert len(trades) == 1
        assert trades[0].sell_order_id == "first"
        assert ask1.status == OrderStatus.FILLED
        assert ask2.status == OrderStatus.OPEN


class TestMatchingEngineMarket:
    def setup_method(self):
        self.engine = MatchingEngine(max_price_cents=50_000)

    def test_market_order_no_liquidity_rejected(self):
        o = _market(OrderSide.BID, 100)
        trades = self.engine.submit(o)
        assert trades == []
        assert o.status == OrderStatus.REJECTED

    def test_market_order_full_fill(self):
        self.engine.submit(_limit(OrderSide.ASK, 10_000, 100, "resting"))
        buy = _market(OrderSide.BID, 100)
        trades = self.engine.submit(buy)
        assert len(trades) == 1
        assert trades[0].quantity == 100
        assert buy.status == OrderStatus.FILLED

    def test_market_order_sweep_three_levels(self):
        for px, qty in [(10_000, 30), (10_100, 40), (10_200, 30)]:
            self.engine.submit(_limit(OrderSide.ASK, px, qty))
        sell = _market(OrderSide.BID, 90)
        trades = self.engine.submit(sell)
        assert len(trades) == 3
        assert sell.status == OrderStatus.FILLED
        assert sum(t.quantity for t in trades) == 90
        assert trades[0].price == 10_000
        assert trades[1].price == 10_100
        assert trades[2].price == 10_200

    def test_market_sell_hits_bids(self):
        self.engine.submit(_limit(OrderSide.BID, 9_900, 200))
        sell = _market(OrderSide.ASK, 150)
        trades = self.engine.submit(sell)
        assert len(trades) == 1
        assert trades[0].price == 9_900
        assert trades[0].quantity == 150
        assert sell.status == OrderStatus.FILLED


class TestMatchingEngineCancellation:
    def setup_method(self):
        self.engine = MatchingEngine(max_price_cents=50_000)

    def test_cancel_removes_from_book(self):
        o = _limit(OrderSide.BID, 10_000, 100, "my-bid")
        self.engine.submit(o)
        result = self.engine.cancel("my-bid")
        assert result is not None
        assert result.status == OrderStatus.CANCELLED
        assert self.engine.book.order_count() == 0

    def test_cancel_unknown_order(self):
        assert self.engine.cancel("ghost") is None

    def test_cancelled_order_not_matched(self):
        o = _limit(OrderSide.ASK, 10_000, 100, "to-cancel")
        self.engine.submit(o)
        self.engine.cancel("to-cancel")
        bid = _limit(OrderSide.BID, 10_000, 100)
        trades = self.engine.submit(bid)
        assert trades == []


class TestMatchingEngineEdgeCases:
    def setup_method(self):
        self.engine = MatchingEngine(max_price_cents=50_000)

    def test_partial_fill_then_cancel_remainder(self):
        ask = _limit(OrderSide.ASK, 10_000, 40, "ask")
        bid = _limit(OrderSide.BID, 10_000, 100, "bid")
        self.engine.submit(ask)
        self.engine.submit(bid)
        # bid still resting with 60
        result = self.engine.cancel("bid")
        assert result.status == OrderStatus.CANCELLED

    def test_latency_stats_populated(self):
        for i in range(50):
            self.engine.submit(_limit(OrderSide.BID, 10_000 + i, 10))
        pcts = self.engine.latency_percentiles()
        assert "p50_us" in pcts
        assert "p99_us" in pcts
        assert pcts["count"] == 50

    def test_zero_remaining_order_not_rested(self):
        """A fully filled order must not be added to the book."""
        ask = _limit(OrderSide.ASK, 10_000, 100)
        bid = _limit(OrderSide.BID, 10_000, 100)
        self.engine.submit(ask)
        self.engine.submit(bid)
        # Both fully filled — book should be empty
        assert self.engine.book.order_count() == 0
