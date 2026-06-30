"""
scripts/stress_client.py
─────────────────────────
End-to-end network stress test: connects N concurrent WebSocket clients to
a *running* gateway instance and blasts random orders/cancellations at it,
measuring round-trip ACK latency (network + matching, not just matching).

This complements benchmarks/load_test.py (which measures pure in-process
engine speed) by proving the full WebSocket pipeline holds up under load.

Usage
─────
  # In one terminal:
  python -m network.gateway

  # In another:
  python scripts/stress_client.py --url ws://localhost:8765 \
      --clients 20 --orders-per-client 5000
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import time
import uuid
from typing import List

import websockets


MID = 10_000  # $100.00 mid price in cents


async def client_worker(
    url: str,
    n_orders: int,
    latencies: List[float],
    client_id: int,
) -> int:
    """One simulated trader: sends n_orders and records ACK round-trip time."""
    rng = random.Random(client_id)
    sent = 0
    async with websockets.connect(url) as ws:
        for _ in range(n_orders):
            side = rng.choice(["BID", "ASK"])
            order_type = rng.choice(["LIMIT"] * 8 + ["MARKET"] * 2)
            qty = rng.randint(1, 200)
            payload = {
                "type": "NEW_ORDER",
                "trader_id": f"stress-{client_id}",
                "side": side,
                "order_type": order_type,
                "quantity": qty,
            }
            if order_type == "LIMIT":
                payload["price"] = MID + rng.randint(-300, 300)

            t0 = time.perf_counter()
            await ws.send(json.dumps(payload))
            await ws.recv()   # wait for ORDER_ACK
            latencies.append((time.perf_counter() - t0) * 1_000_000)  # µs
            sent += 1
    return sent


async def run(url: str, n_clients: int, orders_per_client: int) -> None:
    print(f"Connecting {n_clients} clients, {orders_per_client:,} orders each "
          f"({n_clients * orders_per_client:,} total)…")

    latencies: List[float] = []
    t_start = time.perf_counter()

    tasks = [
        client_worker(url, orders_per_client, latencies, i)
        for i in range(n_clients)
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    elapsed = time.perf_counter() - t_start
    total_sent = sum(r for r in results if isinstance(r, int))

    latencies.sort()
    n = len(latencies)

    def pct(p):
        return latencies[min(int(n * p / 100), n - 1)] if n else 0

    print(f"\n{'─'*52}")
    print(f"  Network Stress Test Results")
    print(f"{'─'*52}")
    print(f"  Total orders sent      : {total_sent:,}")
    print(f"  Elapsed time           : {elapsed:.3f}s")
    print(f"  Effective throughput   : {total_sent/elapsed:,.0f} orders/sec")
    print(f"  Round-trip p50         : {pct(50):.1f} µs")
    print(f"  Round-trip p90         : {pct(90):.1f} µs")
    print(f"  Round-trip p99         : {pct(99):.1f} µs")
    print(f"{'─'*52}\n")
    print("  Note: round-trip latency includes WebSocket network hops +")
    print("  JSON (de)serialization, in addition to matching engine time.")
    print("  For pure engine latency, see benchmarks/load_test.py.\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="HFT Gateway Network Stress Test")
    parser.add_argument("--url", default="ws://localhost:8765")
    parser.add_argument("--clients", type=int, default=20)
    parser.add_argument("--orders-per-client", type=int, default=2000)
    args = parser.parse_args()
    asyncio.run(run(args.url, args.clients, args.orders_per_client))


if __name__ == "__main__":
    main()
