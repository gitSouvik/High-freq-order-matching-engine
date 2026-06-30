# Benchmarks

All numbers below are real, measured output from the scripts in this repository — not estimates. Every result is fully reproducible by running the exact commands shown.

---

## Table of Contents

- [Test Environment](#test-environment)
- [1. Matching Engine Throughput & Latency](#1-matching-engine-throughput--latency)
- [2. O(1) Cancellation Throughput](#2-o1-cancellation-throughput)
- [3. Fenwick Tree Range-Sum Queries](#3-fenwick-tree-range-sum-queries)
- [4. End-to-End Network Throughput (WebSocket Gateway)](#4-end-to-end-network-throughput-websocket-gateway)
- [Reproducing All Results](#reproducing-all-results)

---

## Test Environment

```
CPU      : Intel(R) Xeon(R) Processor @ 2.80GHz
           (single core used — engine is single-threaded by design)
OS       : Linux 6.18 x86_64
Python   : 3.12.3 (CPython, no JIT)
```

> Numbers on your machine will differ with CPU clock speed and memory bandwidth, but the **relative story** — O(1) cancel ≫ O(log N) match ≫ what a naive O(N) scan would give you — holds everywhere.

---

## 1. Matching Engine Throughput & Latency

**Command:**
```bash
python -m benchmarks.load_test --orders 200000 --save
```

**Methodology:** The engine is first warmed up with 5,000 resting limit orders (excluded from timing). Then 200,000 orders are generated with a fixed random seed:
- 15% market orders, 85% limit orders
- Prices distributed within a ±$3.00 band around a $100.00 mid-price

Orders are submitted one at a time. Per-order wall-clock latency is captured via `time.time_ns()` immediately before and after each `MatchingEngine.submit()` call. No I/O, no serialisation — pure in-process matching speed.

**Result:**
```
┌──────────────────────────────────────────────────┐
│           HFT Engine Load Test Results           │
├──────────────────────────────────────────────────┤
│  Orders processed             200,000            │
│  Trades generated             172,521            │
│  Elapsed time                  2.292s            │
│  Throughput                 87,252 ops/s         │
│                                                  │
│  Latency p50                   6.87 µs           │
│  Latency p90                  23.85 µs           │
│  Latency p99                  48.29 µs           │
│  Latency p99.9                80.79 µs           │
│  Latency min                   2.26 µs           │
│  Latency max               42476.72 µs           │
│                                                  │
│  Live book orders              32,051            │
│  Bid price levels                 136            │
│  Ask price levels                 115            │
└──────────────────────────────────────────────────┘
```

**Reading the tail latency.** The p99.9 (80.79 µs) is roughly 12× the p50. The single max outlier (42.5ms) is a Python-runtime artifact — most likely a GC pause or OS scheduling jitter on a shared/virtualised core — not a property of the algorithm.

This is exactly why **percentile reporting** matters for a latency-sensitive system: a single mean would hide both the tight p50–p99 band and the existence of that outlier. In a production deployment this tail would be addressed with `gc.freeze()`, generational GC tuning, and CPU pinning — infrastructure concerns orthogonal to the matching algorithm itself.

**Why 200K orders produced only 32K live book orders:** With 85% limit orders and a fairly tight ±$3 random price band, the large majority of incoming limit orders cross and fill against the resting book rather than resting themselves. This is intentional — it stresses the *matching* path, not just the insert path.

---

## 2. O(1) Cancellation Throughput

**Command:**
```bash
python -m benchmarks.load_test   # runs automatically as part of the full suite
```

**Methodology:** Fill the book with 100,000 random limit orders. Collect the IDs of every order still resting. Cancel 50,000 of them and time only the cancellation loop.

**Result:**
```
Cancelled 17,183 orders in 0.0646s → 773,974 cancels/sec
```

> Only 17,183 of the 50,000 sampled IDs were still resting at cancel-time — the rest had already been matched away. The throughput number reflects only successful, live cancellations.

**Why O(1) cancellation matters.** An O(N) "scan every price level" implementation against a book of ~30,000 live orders would walk an average of 15,000 nodes per cancel. At 773K cancels/sec with O(1), that same workload would take **orders of magnitude** longer with a naive scan. The whole point of the `order_id → DLLNode` map (see [docs/ARCHITECTURE.md §4](./docs/ARCHITECTURE.md#4-the-o1-cancellation-map)) is that cancellation cost is **structurally independent of book size.**

---

## 3. Fenwick Tree Range-Sum Queries

**Command:**
```bash
python -m benchmarks.load_test   # runs automatically as part of the full suite
```

**Methodology:** Seed the book with 5,000 resting orders. Issue 500,000 random `range_sum(lo, hi)` queries against the bid-side Fenwick tree, with `lo`/`hi` randomly chosen within the book's active price band.

**Result:**
```
500,000 range queries in 0.6630s → 754,138 queries/sec (1.326 µs avg)
```

This is the "how much volume sits between $100 and $105?" query — useful for risk systems and market-making bots. The Fenwick tree answers it in O(log N) with no iteration over price levels.

---

## 4. End-to-End Network Throughput (WebSocket Gateway)

This benchmark measures the **full pipeline** — JSON serialisation, TCP/WebSocket framing, the `asyncio` event loop, queueing, and matching — not just the matching core in isolation.

**Commands (two terminals):**
```bash
# Terminal 1 — start the gateway
python -m network.gateway --port 8765

# Terminal 2 — run the stress client
python scripts/stress_client.py --url ws://localhost:8765 \
    --clients 20 --orders-per-client 1000
```

**Methodology:** 20 concurrent WebSocket clients each submit 1,000 orders sequentially, waiting for the `ORDER_ACK` round-trip before sending the next order. This simulates 20 independent traders hammering the gateway simultaneously.

**Result:**
```
────────────────────────────────────────────────────
  Network Stress Test Results
────────────────────────────────────────────────────
  Total orders sent      : 20,000
  Elapsed time           : 3.994s
  Effective throughput   : 5,007 orders/sec
  Round-trip p50         : 169.8 µs
  Round-trip p90         : 13,765.8 µs
  Round-trip p99         : 20,048.1 µs
────────────────────────────────────────────────────

  Note: round-trip latency includes WebSocket network hops +
  JSON (de)serialization, in addition to matching engine time.
  For pure engine latency, see benchmarks/load_test.py.
```

**Why this is ~17× slower than the raw matching throughput — and why that's expected.**

The 87K ops/sec figure in §1 measures only `MatchingEngine.submit()` in a tight Python loop with zero I/O. This end-to-end figure additionally includes:

- Real OS-level TCP round-trips over loopback
- JSON encode/decode on every message (both directions)
- Python's `asyncio` event-loop scheduling overhead across 20 concurrent connections
- **The benchmark and the gateway were run on the same single CPU core** inside a sandboxed container, so 20 client coroutines and the server's event loop were competing for the same core

The widening p90/p99 tail relative to the in-process benchmark is consistent with that resource contention. Run the gateway and stress client on **separate physical machines** (or at minimum separate cores) for a realistic picture of network-layer latency in isolation.

---

## Reproducing All Results

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Engine correctness — 58 tests
pytest tests/ -v

# 3. Engine throughput + latency + cancellation + Fenwick benchmarks
python -m benchmarks.load_test --orders 200000 --save

# 4. Live network stress test (requires gateway running separately)
python -m network.gateway &
python scripts/stress_client.py --clients 20 --orders-per-client 1000
```

Raw JSON output from the last benchmark run is saved to [`benchmarks/results/benchmark_results.json`](./benchmarks/results/benchmark_results.json) when `--save` is passed.
