<div align="center">

# ⚡ HFT Order Matching Engine

**A production-grade, in-memory limit order book and matching engine built from first principles in Python.**

Implements the same core data structures used in real exchange matching engines — heaps, intrusive doubly linked lists, Fenwick trees — fronted by an `asyncio` WebSocket gateway and visualized with a real-time terminal console.

[![Tests](https://img.shields.io/badge/tests-58%20passed-brightgreen?style=flat-square)](./tests)
[![Coverage](https://img.shields.io/badge/coverage-92%25-brightgreen?style=flat-square)](./tests)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-lightgrey?style=flat-square)](./LICENSE)
[![WebSocket](https://img.shields.io/badge/gateway-WebSocket-informational?style=flat-square)](./network/gateway.py)

</div>

---

## Performance at a Glance

```
┌────────────────────────────────────────────────────┐
│  Metric                           Result           │
├────────────────────────────────────────────────────┤
│  Throughput (matching core)     87,252 orders/sec  │
│  Latency p50                     6.87 µs           │
│  Latency p99                    48.29 µs           │
│  O(1) Cancellation            773,974 cancels/sec  │
│  Fenwick range queries        754,138 queries/sec  │
└────────────────────────────────────────────────────┘
```

*Single CPU core, pure in-process matching. Full methodology → [BENCHMARKS.md](./BENCHMARKS.md)*

---

## Table of Contents

- [Why This Project](#why-this-project)
- [Architecture](#architecture)
- [Repository Layout](#repository-layout)
- [Prerequisites](#prerequisites)
- [Quickstart](#quickstart)
- [Live Demo: 3-Terminal Setup](#live-demo-3-terminal-setup)
- [Order Types & Matching Rules](#order-types--matching-rules)
- [WebSocket API](#websocket-api)
- [Running Tests](#running-tests)
- [Running Benchmarks](#running-benchmarks)
- [What's Deliberately Not in This Engine](#whats-deliberately-not-in-this-engine)
- [Contributing](#contributing)
- [License](#license)

---

## Why This Project

Most student order-book implementations use a sorted list or a naive dictionary scan to find the best price, and a linear search to cancel an order. That works at toy scale — it falls over immediately under real trading volumes.

This project uses the **same data structure decisions** a real exchange matching engine would make, and proves it with reproducible benchmark numbers:

| Operation | Data Structure | Complexity |
|---|---|---|
| Best bid / best ask | Max-heap / Min-heap (lazy deletion) | **O(1)** amortised |
| Insert a resting limit order | Heap push + DLL append | O(log N) |
| Cancel a resting order | Hash map → node pointer → DLL unlink | **O(1)** |
| FIFO priority at a price level | Intrusive doubly linked list | O(1) per match |
| Volume between two prices | Fenwick tree (Binary Indexed Tree) | **O(log N)** |
| L2 snapshot (top 10 levels) | Sorted view over live price levels | O(K log N) |

> **N** = number of distinct price levels, not number of orders. The engine has been load-tested with 32,000+ live resting orders across 250 price levels.

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│                              CLIENTS                                  │
│   React L2 Console  ·  Terminal UI (rich)  ·  Stress-test clients    │
└──────────────────────────┬───────────────────────────────────────────┘
                           │ WebSocket (JSON)
┌──────────────────────────▼───────────────────────────────────────────┐
│                      network/gateway.py                               │
│   asyncio WebSocket server · per-connection coroutines               │
│   inbound orders → asyncio.Queue → single-consumer processor task    │
│   (single-writer principle — no locks, mirrors the Disruptor pattern)│
└──────────────────────────┬───────────────────────────────────────────┘
                           │ Order / Cancel
┌──────────────────────────▼───────────────────────────────────────────┐
│                   engine/matching_engine.py                           │
│   Price-time priority (FIFO) matching, partial fills,                │
│   MARKET order sweeps, LIMIT order resting                           │
└──────────────────────────┬───────────────────────────────────────────┘
                           │
┌──────────────────────────▼───────────────────────────────────────────┐
│                      engine/order_book.py                             │
│  ┌────────────────┐  ┌────────────────┐  ┌──────────────────────┐   │
│  │  Bid max-heap  │  │  Ask min-heap  │  │ order_id → DLLNode   │   │
│  │  (lazy delete) │  │  (lazy delete) │  │ (O(1) cancel map)    │   │
│  └───────┬────────┘  └───────┬────────┘  └──────────────────────┘   │
│          │                   │                                       │
│  ┌───────▼───────────────────▼──────┐  ┌───────────────────────┐    │
│  │  PriceLevel → DoublyLinkedList   │  │  Fenwick Tree (bids)  │    │
│  │  (FIFO order queue per price)    │  │  Fenwick Tree (asks)  │    │
│  └──────────────────────────────────┘  │  (range-sum volume)   │    │
│                                        └───────────────────────┘    │
└──────────────────────────────────────────────────────────────────────┘
```

Full design rationale — why heaps use lazy deletion, how the Fenwick tree is indexed, the concurrency model — is in [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md).

---

## Repository Layout

```
hft-engine/
├── engine/                    # Core matching engine — pure Python, zero runtime deps
│   ├── order.py               # Order, Trade dataclasses and enums
│   ├── dll.py                 # Intrusive doubly linked list (O(1) cancel)
│   ├── fenwick.py             # Fenwick tree / BIT (O(log N) range-sum queries)
│   ├── order_book.py          # Heaps + price levels + Fenwick integration
│   └── matching_engine.py     # Matching algorithm, price-time priority (FIFO)
│
├── network/                   # asyncio WebSocket gateway
│   ├── gateway.py             # Server entry point, connection manager, broadcaster
│   └── protocol.py            # JSON message schema helpers
│
├── scripts/
│   ├── terminal_ui.py         # Live CLI order book console (requires rich)
│   └── stress_client.py       # End-to-end network stress test (20+ clients)
│
├── benchmarks/
│   ├── load_test.py           # 200K-order throughput + latency + Fenwick benchmark
│   └── results/               # Saved JSON benchmark output
│
├── ui/                        # React + Vite L2 order book console
│   └── src/
│
├── tests/                     # 58 unit tests, 92% coverage on engine/
│   ├── test_dll.py
│   ├── test_fenwick.py
│   ├── test_matching_engine.py
│   └── test_order_book.py
│
├── docs/
│   ├── ARCHITECTURE.md        # Deep-dive: every data structure decision + rationale
│   └── API.md                 # Full WebSocket message schema reference
│
├── .github/workflows/ci.yml   # CI: test + coverage on every push
├── pyproject.toml
├── requirements.txt
└── BENCHMARKS.md              # Reproducible benchmark methodology and raw output
```

---

## Prerequisites

| Requirement | Version | Notes |
|---|---|---|
| Python | ≥ 3.10 | Engine and gateway |
| Node.js | ≥ 18 | Only for the React web console |
| `websockets` | ≥ 13.0 | Auto-installed via `requirements.txt` |
| `rich` | ≥ 13.0 | For the terminal UI only |

---

## Quickstart

**1. Clone and install**

```bash
git clone https://github.com/<your-username>/hft-matching-engine.git
cd hft-matching-engine

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt
```

**2. Verify the installation**

```bash
pytest tests/ -v
```

Expected output:
```
tests/test_dll.py::TestDoublyLinkedList::test_append_single PASSED
tests/test_dll.py::TestDoublyLinkedList::test_fifo_order PASSED
...
tests/test_order_book.py::TestOrderBook::test_order_count_tracks_adds_and_cancels PASSED

========================================= 58 passed in 0.34s =========================================
```

---

## Live Demo: 3-Terminal Setup

This is the recommended way to experience the engine end-to-end. Open **three terminal tabs**, activate the virtual environment in each (`source .venv/bin/activate`), and run one command per tab.

---

### 🖥️ Terminal 1 — Gateway (Matching Engine)

Starts the `asyncio` WebSocket server. All orders from all clients funnel through a single queue into the matching engine — no locks needed.

```bash
python -m network.gateway --port 8765
```

**Output:**
```
[INFO] hft.gateway: Starting HFT gateway on ws://0.0.0.0:8765
[INFO] websockets.server: server listening on 0.0.0.0:8765
```

Leave this terminal running. The engine is now live and waiting for connections.

---

### 📊 Terminal 2 — Live Order Book Console

Connects to the gateway and renders the L2 order book, trade tape, and real-time performance metrics using `rich`.

```bash
python scripts/terminal_ui.py --url ws://localhost:8765
```

**Initial output (empty book — no orders yet):**
```
────────────────────────── HFT Matching Engine — Terminal Console ──────────────────────────
  🟢 CONNECTED

  Best Bid: —   Spread: —   Best Ask: —

                                  L2 ORDER BOOK
  ┌───────────────────────┬─────────────┬─────────────┬───────────────────────┐
  │               BID QTY │     BID     │     ASK     │ ASK QTY               │
  ├───────────────────────┼─────────────┼─────────────┼───────────────────────┤
  │                       │             │             │                       │
  └───────────────────────┴─────────────┴─────────────┴───────────────────────┘
  Throughput: 0.0 ops/s   p50: —µs   p99: —µs   Live orders: 0

                                   TRADE TAPE
  ┌─────────────────────────────┬──────────────┬────────────────────────────┐
  │                       PRICE │          QTY │                       TIME │
  └─────────────────────────────┴──────────────┴────────────────────────────┘
```

**Output after Terminal 3 sends orders (fully live):**
```
────────────────────────── HFT Matching Engine — Terminal Console ──────────────────────────
  🟢 CONNECTED

  Best Bid: $100.50   Spread: $0.10   Best Ask: $100.60

                                  L2 ORDER BOOK
  ┌───────────────────────┬─────────────┬─────────────┬───────────────────────┐
  │               BID QTY │     BID     │     ASK     │ ASK QTY               │
  ├───────────────────────┼─────────────┼─────────────┼───────────────────────┤
  │                 3,241 │   $100.50   │   $100.60   │ 1,890                 │
  │                 1,780 │   $100.45   │   $100.65   │ 2,340                 │
  │                 2,105 │   $100.40   │   $100.70   │ 980                   │
  │                   890 │   $100.35   │   $100.75   │ 1,560                 │
  └───────────────────────┴─────────────┴─────────────┴───────────────────────┘
  Throughput: 85,124 ops/s   p50: 6.8µs   p99: 48.2µs   Live orders: 32,051

                                   TRADE TAPE
  ┌─────────────────────────────┬──────────────┬────────────────────────────┐
  │                       PRICE │          QTY │                       TIME │
  ├─────────────────────────────┼──────────────┼────────────────────────────┤
  │                    $100.60  │          143 │            14:03:11.482    │
  │                    $100.55  │           78 │            14:03:11.479    │
  │                    $100.50  │          201 │            14:03:11.476    │
  │                    $100.60  │           56 │            14:03:11.472    │
  └─────────────────────────────┴──────────────┴────────────────────────────┘
```

---

### ⚡ Terminal 3 — Stress Client (Order Traffic)

Launches 20 concurrent simulated traders, each firing 1,000 orders at the gateway. Once you run this, switch back to Terminal 2 to watch the book fill up in real time.

```bash
python scripts/stress_client.py --clients 20 --orders-per-client 1000
```

**Output:**
```
Connecting 20 clients, 1,000 orders each (20,000 total)…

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

> **Note:** The ~5,007 orders/sec end-to-end figure versus 87,252 ops/sec in-process is expected — the network figure includes real TCP round-trips, JSON serialisation, and the `asyncio` event loop overhead on top of the matching core. See [BENCHMARKS.md §4](./BENCHMARKS.md#4-end-to-end-network-throughput-websocket-gateway) for the full explanation.

---

### Alternative: Web Console (React + Vite)

If you prefer a browser-based dashboard instead of the terminal console:

```bash
cd ui
npm install
npm run dev
# Open http://localhost:5173
```

---

## Order Types & Matching Rules

### Limit Orders
Execute immediately against any crossing liquidity at the specified price **or better**. Any unfilled remainder rests in the book at the limit price, ordered by arrival time (FIFO) against other orders at the same price level.

### Market Orders
Sweep the book starting at the best available price, consuming successive price levels until the requested quantity is fully filled or liquidity is exhausted. **Unfilled remainder is not rested** — it is reported as partially filled or rejected, matching real exchange behaviour.

### Partial Fills
- **Incoming order larger than best resting order:** generates a trade for the resting order's full size, decrements the incoming order's remaining quantity, and continues to the next order/level.
- **Incoming order smaller than resting order:** generates a trade for the incoming size and leaves the resting order's reduced quantity in the book.

### Cancellation
O(1) complexity. The order ID maps directly to its node in the price level's doubly linked list — removal never requires scanning the book regardless of book size.

---

## WebSocket API

The gateway exposes a single WebSocket endpoint at `ws://localhost:8765`. All messages are JSON with a top-level `type` field. No authentication or handshake is required.

### Quick Reference

| Direction | Message Type | Description |
|---|---|---|
| Client → Server | `NEW_ORDER` | Submit a limit or market order |
| Client → Server | `CANCEL_ORDER` | Cancel a resting order by ID |
| Client → Server | `SUBSCRIBE` | Subscribe to `market_data` or `trades` channel |
| Client → Server | `PING` | Heartbeat |
| Server → Client | `ORDER_ACK` | Confirmation of order processing |
| Server → Client | `ORDER_UPDATE` | Status change on a resting order |
| Server → Client | `TRADE` | Trade execution (broadcast to `trades` subscribers) |
| Server → Client | `L2_SNAPSHOT` | Top-10 order book snapshot every 50ms |
| Server → Client | `METRICS` | Engine performance stats (broadcast every 1s) |
| Server → Client | `ERROR` | Error response |
| Server → Client | `PONG` | Heartbeat reply |

### Minimal Example (Python)

```python
import asyncio, json, websockets

async def main():
    async with websockets.connect("ws://localhost:8765") as ws:
        # Subscribe to market data
        await ws.send(json.dumps({"type": "SUBSCRIBE", "channel": "market_data"}))

        # Place a limit buy order for 100 shares at $100.50
        await ws.send(json.dumps({
            "type":       "NEW_ORDER",
            "side":       "BID",
            "order_type": "LIMIT",
            "quantity":   100,
            "price":      10050,   # $100.50 in cents
        }))

        ack = json.loads(await ws.recv())
        print(f"Order {ack['order']['order_id']} → {ack['order']['status']}")

asyncio.run(main())
```

Full schema documentation → [docs/API.md](./docs/API.md)

---

## Running Tests

```bash
source .venv/bin/activate
pytest tests/ -v
```

```
tests/test_dll.py::TestDoublyLinkedList::test_append_single PASSED             [  2%]
tests/test_dll.py::TestDoublyLinkedList::test_fifo_order PASSED                [  4%]
tests/test_dll.py::TestDoublyLinkedList::test_remove_head PASSED               [  6%]
tests/test_dll.py::TestDoublyLinkedList::test_remove_tail PASSED               [  8%]
tests/test_dll.py::TestDoublyLinkedList::test_remove_middle PASSED             [ 10%]
...
tests/test_matching_engine.py::TestMatchingEngineLimit::test_limit_exact_match PASSED
tests/test_matching_engine.py::TestMatchingEngineMarket::test_market_order_full_fill PASSED
tests/test_matching_engine.py::TestMatchingEngineCancellation::test_cancel_removes_from_book PASSED
...
tests/test_order_book.py::TestOrderBook::test_fifo_order_within_price_level PASSED

======================================= 58 passed in 0.34s =======================================
```

**Coverage report:**
```bash
pytest tests/ --cov=engine --cov-report=term-missing
```

---

## Running Benchmarks

```bash
python -m benchmarks.load_test --orders 200000 --save
```

```
────────────────────────────────────────────────────
  HFT Order Matching Engine — Benchmark Suite
────────────────────────────────────────────────────

[1/3] Order Matching Throughput
  Warming up engine with 5,000 resting orders…
  Generating 200,000 test orders…
  Running 200,000 orders through the engine…

┌──────────────────────────────────────────────────┐
│           HFT Engine Load Test Results           │
├──────────────────────────────────────────────────┤
│  Orders processed             200,000            │
│  Trades generated             172,521            │
│  Elapsed time                  2.219s            │
│  Throughput                 90,134 ops/s         │
│                                                  │
│  Latency p50                   8.00 µs           │
│  Latency p90                  21.00 µs           │
│  Latency p99                  39.00 µs           │
│  Latency p99.9                60.00 µs           │
│  Latency min                   2.00 µs           │
│  Latency max                1856.00 µs           │
│                                                  │
│  Live book orders              32,051            │
│  Bid price levels                 136            │
│  Ask price levels                 115            │
└──────────────────────────────────────────────────┘

[2/3] O(1) Cancellation Throughput
  Cancelled 17,183 orders in 0.0662s → 755,507 cancels/sec

[3/3] Fenwick Tree Range-Sum Queries
  500,000 range queries in 1.1075s → 451,487 queries/sec (2.215 µs avg)
```

Results are saved to `benchmarks/results/benchmark_results.json` when `--save` is passed. Full methodology → [BENCHMARKS.md](./BENCHMARKS.md)

---

## What's Deliberately Not in This Engine

| Omission | Rationale |
|---|---|
| **Persistence / database** | The book is intentionally in-memory only. Durability is a separate concern (append-only WAL + snapshotting) and would dilute the focus on matching-path data structures. The `on_trade` callback hook is where you'd attach it. |
| **Multi-instrument routing** | One `MatchingEngine` = one order book = one instrument. Multiple instruments means multiple engine instances behind a router — a natural extension, but out of scope. |
| **Matching-engine multithreading** | All matching runs in a single coroutine by design. This is the same single-writer principle production matching engines use, not a limitation. |

---

## Contributing

See [CONTRIBUTING.md](./CONTRIBUTING.md) for setup instructions, PR requirements (tests, no float prices, benchmark delta on hot-path changes), and code style guidelines.

---

## License

MIT — see [LICENSE](./LICENSE).
