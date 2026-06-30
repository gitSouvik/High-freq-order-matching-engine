"""
benchmarks/load_test.py
───────────────────────
High-throughput load test of the matching engine core.

Bypasses the network layer to measure pure engine performance.

Usage
─────
  python -m benchmarks.load_test [--orders 200000] [--seed 42] [--save]

Output (example)
─────────────────
  ┌──────────────────────────────────────────────┐
  │  HFT Engine Load Test — 200,000 orders       │
  │  Throughput  : 148,302 orders/sec            │
  │  Latency p50 : 3.2 µs                        │
  │  Latency p90 : 8.7 µs                        │
  │  Latency p99 : 22.4 µs                       │
  │  Latency p999: 61.8 µs                       │
  │  Trades generated: 94,117                    │
  └──────────────────────────────────────────────┘
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
import uuid
from pathlib import Path
from typing import List

# Allow running from repo root
sys.path.insert(0, str(Path(__file__).parent.parent))

from engine.matching_engine import MatchingEngine
from engine.order import Order, OrderSide, OrderType


# ─────────────────────────── Order generation ────────────────────────────────

# Mid-price is $100.00 (10_000 cents); spread ±$5.00
MID   = 10_000   # cents
TICK  =      1   # 1 cent tick size
SPREAD_HALF = 100  # ±$1.00

def _random_limit_order(rng: random.Random) -> Order:
    side  = rng.choice([OrderSide.BID, OrderSide.ASK])
    skew  = rng.randint(-SPREAD_HALF * 3, SPREAD_HALF * 3)
    price = max(1, MID + skew)
    qty   = rng.randint(1, 500)
    return Order(
        order_id=str(uuid.uuid4()),
        side=side,
        order_type=OrderType.LIMIT,
        price=price,
        quantity=qty,
    )

def _random_market_order(rng: random.Random) -> Order:
    return Order(
        order_id=str(uuid.uuid4()),
        side=rng.choice([OrderSide.BID, OrderSide.ASK]),
        order_type=OrderType.MARKET,
        quantity=rng.randint(1, 200),
    )

def _generate_orders(n: int, seed: int, market_pct: float = 0.15) -> List[Order]:
    rng = random.Random(seed)
    orders = []
    for _ in range(n):
        if rng.random() < market_pct:
            orders.append(_random_market_order(rng))
        else:
            orders.append(_random_limit_order(rng))
    return orders


# ─────────────────────────── Benchmark runner ────────────────────────────────

def run_benchmark(n_orders: int = 200_000, seed: int = 42) -> dict:
    """
    Warm up the engine, then process n_orders and collect per-order latencies.
    """
    engine = MatchingEngine(max_price_cents=50_000)

    # ── Warm-up: seed the book with resting limit orders ────────────────────
    print(f"  Warming up engine with 5,000 resting orders…")
    warmup_rng = random.Random(seed ^ 0xDEAD)
    for _ in range(5_000):
        o = _random_limit_order(warmup_rng)
        engine.submit(o)
    engine.reset_latency_stats()   # discard warmup latencies

    # ── Generate test workload ───────────────────────────────────────────────
    print(f"  Generating {n_orders:,} test orders…")
    orders = _generate_orders(n_orders, seed)

    # ── Hot run ──────────────────────────────────────────────────────────────
    print(f"  Running {n_orders:,} orders through the engine…")
    t_start = time.perf_counter()

    for order in orders:
        engine.submit(order)

    elapsed = time.perf_counter() - t_start
    throughput = n_orders / elapsed

    # ── Latency analysis ─────────────────────────────────────────────────────
    latencies_us = sorted(ns / 1_000 for ns in engine._latencies_ns)
    n = len(latencies_us)

    def pct(p: float) -> float:
        return latencies_us[min(int(n * p / 100), n - 1)]

    results = {
        "n_orders":            n_orders,
        "n_trades":            engine.trades_generated,
        "elapsed_s":           round(elapsed, 4),
        "throughput_ops_sec":  round(throughput, 1),
        "latency_min_us":      round(latencies_us[0],   2),
        "latency_p50_us":      round(pct(50),  2),
        "latency_p90_us":      round(pct(90),  2),
        "latency_p99_us":      round(pct(99),  2),
        "latency_p999_us":     round(pct(99.9),2),
        "latency_max_us":      round(latencies_us[-1], 2),
        "book_live_orders":    engine.book.order_count(),
        "book_bid_levels":     len(engine.book._bid_levels),
        "book_ask_levels":     len(engine.book._ask_levels),
    }
    return results


def print_results(r: dict) -> None:
    w = 50
    print()
    print("┌" + "─" * w + "┐")
    print(f"│{'HFT Engine Load Test Results':^{w}}│")
    print("├" + "─" * w + "┤")
    rows = [
        ("Orders processed",  f"{r['n_orders']:>12,}"),
        ("Trades generated",  f"{r['n_trades']:>12,}"),
        ("Elapsed time",      f"{r['elapsed_s']:>11.3f}s"),
        ("Throughput",        f"{r['throughput_ops_sec']:>9,.0f} ops/s"),
        ("",                  ""),
        ("Latency p50",       f"{r['latency_p50_us']:>10.2f} µs"),
        ("Latency p90",       f"{r['latency_p90_us']:>10.2f} µs"),
        ("Latency p99",       f"{r['latency_p99_us']:>10.2f} µs"),
        ("Latency p99.9",     f"{r['latency_p999_us']:>10.2f} µs"),
        ("Latency min",       f"{r['latency_min_us']:>10.2f} µs"),
        ("Latency max",       f"{r['latency_max_us']:>10.2f} µs"),
        ("",                  ""),
        ("Live book orders",  f"{r['book_live_orders']:>12,}"),
        ("Bid price levels",  f"{r['book_bid_levels']:>12,}"),
        ("Ask price levels",  f"{r['book_ask_levels']:>12,}"),
    ]
    for label, value in rows:
        if label == "":
            print("│" + " " * w + "│")
        else:
            line = f"  {label:<24}{value:<{w-26}}"
            print(f"│{line:{w}}│")
    print("└" + "─" * w + "┘")
    print()


# ─────────────────────────── Cancellation benchmark ──────────────────────────

def run_cancel_benchmark(n: int = 100_000, seed: int = 7) -> dict:
    """Measure O(1) cancellation throughput."""
    engine = MatchingEngine(max_price_cents=50_000)
    rng    = random.Random(seed)
    orders = [_random_limit_order(rng) for _ in range(n)]
    order_ids = []

    # Fill the book
    for o in orders:
        engine.submit(o)
        if o.is_active:
            order_ids.append(o.order_id)

    cancel_count = min(len(order_ids), n // 2)
    to_cancel = order_ids[:cancel_count]

    t0 = time.perf_counter()
    cancelled = sum(1 for oid in to_cancel if engine.cancel(oid))
    elapsed = time.perf_counter() - t0

    return {
        "attempted":           cancel_count,
        "cancelled":           cancelled,
        "elapsed_s":           round(elapsed, 6),
        "throughput_ops_sec":  round(cancel_count / elapsed, 1),
    }


# ─────────────────────────── Fenwick range-query benchmark ───────────────────

def run_fenwick_benchmark(n_queries: int = 500_000, seed: int = 13) -> dict:
    """Measure range-sum query throughput on the bid Fenwick tree."""
    engine = MatchingEngine(max_price_cents=50_000)
    rng    = random.Random(seed)

    # Seed the book
    for _ in range(5_000):
        engine.submit(_random_limit_order(rng))

    fenwick = engine.book._bid_fenwick
    queries = [
        (rng.randint(8_000, 9_000), rng.randint(9_001, 10_000))
        for _ in range(n_queries)
    ]

    t0 = time.perf_counter()
    for lo, hi in queries:
        fenwick.range_sum(lo, hi)
    elapsed = time.perf_counter() - t0

    return {
        "queries":             n_queries,
        "elapsed_s":           round(elapsed, 6),
        "throughput_ops_sec":  round(n_queries / elapsed, 1),
        "avg_latency_us":      round(elapsed / n_queries * 1_000_000, 3),
    }


# ─────────────────────────── CLI ─────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="HFT Engine Benchmark Suite")
    parser.add_argument("--orders",  type=int,  default=200_000)
    parser.add_argument("--seed",    type=int,  default=42)
    parser.add_argument("--save",    action="store_true", help="Save JSON results")
    args = parser.parse_args()

    print(f"\n{'─'*52}")
    print(f"  HFT Order Matching Engine — Benchmark Suite")
    print(f"{'─'*52}")

    # ── Matching throughput ──────────────────────────────────────────────────
    print("\n[1/3] Order Matching Throughput")
    r = run_benchmark(args.orders, args.seed)
    print_results(r)

    # ── Cancellation ─────────────────────────────────────────────────────────
    print("[2/3] O(1) Cancellation Throughput")
    cr = run_cancel_benchmark(100_000, args.seed)
    print(f"  Cancelled {cr['cancelled']:,} orders in {cr['elapsed_s']:.4f}s "
          f"→ {cr['throughput_ops_sec']:,.0f} cancels/sec\n")

    # ── Fenwick ──────────────────────────────────────────────────────────────
    print("[3/3] Fenwick Tree Range-Sum Queries")
    fr = run_fenwick_benchmark(500_000, args.seed)
    print(f"  {fr['queries']:,} range queries in {fr['elapsed_s']:.4f}s "
          f"→ {fr['throughput_ops_sec']:,.0f} queries/sec "
          f"({fr['avg_latency_us']:.3f} µs avg)\n")

    # ── Save results ──────────────────────────────────────────────────────────
    if args.save:
        out = {
            "matching":     r,
            "cancellation": cr,
            "fenwick":      fr,
        }
        p = Path(__file__).parent / "results" / "benchmark_results.json"
        p.parent.mkdir(exist_ok=True)
        p.write_text(json.dumps(out, indent=2))
        print(f"  Results saved to {p}")


if __name__ == "__main__":
    main()
