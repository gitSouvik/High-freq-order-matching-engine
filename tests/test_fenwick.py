"""tests/test_fenwick.py — Unit tests for FenwickTree."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from engine.fenwick import FenwickTree


class TestFenwickTree:
    def setup_method(self):
        self.tree = FenwickTree(max_price_cents=10_000)

    def test_empty_prefix(self):
        assert self.tree.prefix_sum(100) == 0
        assert self.tree.prefix_sum(10_000) == 0

    def test_single_update(self):
        self.tree.update(500, 100)
        assert self.tree.prefix_sum(500) == 100
        assert self.tree.prefix_sum(499) == 0
        assert self.tree.prefix_sum(501) == 100

    def test_multiple_updates_same_price(self):
        self.tree.update(1_000, 50)
        self.tree.update(1_000, 30)
        assert self.tree.prefix_sum(1_000) == 80

    def test_negative_delta(self):
        self.tree.update(200, 100)
        self.tree.update(200, -40)
        assert self.tree.prefix_sum(200) == 60

    def test_range_sum_basic(self):
        self.tree.update(100, 10)
        self.tree.update(200, 20)
        self.tree.update(300, 30)
        assert self.tree.range_sum(100, 300) == 60
        assert self.tree.range_sum(100, 200) == 30
        assert self.tree.range_sum(150, 250) == 20
        assert self.tree.range_sum(201, 300) == 30

    def test_range_sum_empty_interval(self):
        self.tree.update(500, 999)
        assert self.tree.range_sum(600, 700) == 0

    def test_range_sum_lo_greater_than_hi(self):
        assert self.tree.range_sum(500, 100) == 0

    def test_range_sum_single_point(self):
        self.tree.update(777, 42)
        assert self.tree.range_sum(777, 777) == 42

    def test_out_of_range_raises(self):
        with pytest.raises(ValueError):
            self.tree.update(0, 1)         # 0 is below MIN
        with pytest.raises(ValueError):
            self.tree.update(10_001, 1)    # above max
        with pytest.raises(ValueError):
            self.tree.prefix_sum(10_001)

    def test_prefix_sum_at_boundaries(self):
        self.tree.update(1, 5)
        self.tree.update(10_000, 7)
        assert self.tree.prefix_sum(1) == 5
        assert self.tree.prefix_sum(10_000) == 12

    def test_total_volume(self):
        prices_vols = [(100, 10), (500, 50), (1000, 100), (5000, 500)]
        total = sum(v for _, v in prices_vols)
        for p, v in prices_vols:
            self.tree.update(p, v)
        assert self.tree.prefix_sum(10_000) == total

    def test_incremental_updates_and_cancellations(self):
        # Simulate adding and partially cancelling orders
        self.tree.update(1000, 200)   # add 200 shares at $10.00
        self.tree.update(1000, -75)   # cancel 75
        self.tree.update(1000, -50)   # fill 50
        assert self.tree.range_sum(1000, 1000) == 75
