"""
engine/fenwick.py
─────────────────
Binary Indexed Tree (Fenwick Tree) for O(log N) prefix/range sum queries
over the order book's price axis.

Problem it solves
-----------------
Traders and risk systems often ask: "How much liquidity (total volume) exists
between $100.00 and $105.00?"

A naïve scan over every price level is O(N) where N can be thousands of levels.
The Fenwick Tree answers this in O(log N) by maintaining partial sums.

Implementation notes
--------------------
• Prices are stored in *cents* (integers) to use as 1-based array indices.
• Backed by array.array('q', ...) for compact 8-byte-per-element storage
  (vs. ~28 bytes for a native Python int in a list).
• Supported price range is configurable; default = $0.01 – $1,000.00
  (1 cent – 100,000 cents).

Complexity
----------
  update(price, delta)     → O(log N)
  prefix_sum(price)        → O(log N)
  range_sum(lo, hi)        → O(log N)
"""

from __future__ import annotations

import array


class FenwickTree:
    """
    1-indexed Fenwick Tree over a range of price levels.

    All prices are in **cents**.

    Parameters
    ----------
    max_price_cents : int
        Highest price (in cents) the tree must support.
        Defaults to 100_000 ($1,000.00).
    """

    def __init__(self, max_price_cents: int = 100_000) -> None:
        if max_price_cents < 1:
            raise ValueError("max_price_cents must be >= 1")
        self._max = max_price_cents
        # 1-indexed; index 0 is unused (standard BIT convention)
        self._tree: array.array = array.array("q", [0] * (max_price_cents + 2))

    # ── Core operations ───────────────────────────────────────────────────────

    def update(self, price_cents: int, delta: int) -> None:
        """
        Add *delta* units of volume at *price_cents*. O(log N).

        Call with positive delta on order add, negative delta on order
        cancel / fill.
        """
        self._validate(price_cents)
        i = price_cents
        while i <= self._max:
            self._tree[i] += delta
            i += i & (-i)   # advance to next responsible index

    def prefix_sum(self, price_cents: int) -> int:
        """
        Total volume from price 1 through *price_cents* (inclusive). O(log N).
        """
        self._validate(price_cents)
        s = 0
        i = price_cents
        while i > 0:
            s += self._tree[i]
            i -= i & (-i)   # strip lowest set bit → parent
        return s

    def range_sum(self, lo_cents: int, hi_cents: int) -> int:
        """
        Total volume in the closed price interval [lo_cents, hi_cents]. O(log N).

        Example
        -------
        >>> tree.range_sum(10_000, 10_500)  # volume between $100.00 and $105.00
        """
        if lo_cents > hi_cents:
            return 0
        if lo_cents <= 1:
            return self.prefix_sum(hi_cents)
        return self.prefix_sum(hi_cents) - self.prefix_sum(lo_cents - 1)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _validate(self, price_cents: int) -> None:
        if not (1 <= price_cents <= self._max):
            raise ValueError(
                f"price {price_cents} cents out of valid range "
                f"[1, {self._max}]"
            )

    def __repr__(self) -> str:
        return (
            f"FenwickTree(max_price_cents={self._max}, "
            f"total_volume={self.prefix_sum(self._max)})"
        )
