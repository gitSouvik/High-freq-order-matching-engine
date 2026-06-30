# Architecture Deep-Dive

This document explains the design decisions behind every data structure in the engine — not just *what* each one is, but *why* it was chosen over the obvious alternative, and what the consequences would be of using a simpler approach.

---

## Table of Contents

1. [Price Representation](#1-price-representation)
2. [Why No Database](#2-why-no-database)
3. [Heaps for Best Bid / Best Ask](#3-heaps-for-best-bid--best-ask)
4. [The O(1) Cancellation Map](#4-the-o1-cancellation-map)
5. [The Doubly Linked List](#5-the-doubly-linked-list)
6. [The Fenwick Tree](#6-the-fenwick-tree)
7. [The Matching Algorithm](#7-the-matching-algorithm)
8. [Concurrency Model](#8-concurrency-model)

---

## 1. Price Representation

**Rule:** All prices in the engine are stored as **integers in cents**. `$103.50` is stored and computed as the integer `10350`. Float division happens only at the display layer (`order.price_display` divides by 100 for human-readable output).

**Why not `float`?**

Floating-point binary representation cannot exactly represent most decimal fractions:

```python
>>> 0.1 + 0.2
0.30000000000000004
```

Accumulating this error across millions of order matches in a financial system is a **correctness bug**, not a rounding curiosity. Two orders at `$100.10` could silently fail to cross because `100.10` is not exactly representable in IEEE 754.

**Why not `decimal.Decimal`?**

`Decimal` gives you arbitrary-precision decimal arithmetic, but at a ~10–30x performance cost over integer arithmetic on the matching hot path. Since prices in this engine are always a whole number of cents, integer arithmetic is both exact and maximally fast.

---

## 2. Why No Database

A relational database forces every order mutation through a transaction log, a lock manager, and (usually) a network round-trip — even SQLite's WAL mode adds microseconds-to-milliseconds of overhead per write.

A matching engine processing tens of thousands of orders per second **cannot afford that on the hot path.**

The standard production pattern — and the one this project follows — is to keep the live book entirely in memory and treat durability as a **separate concern**: an external system appends every accepted order, cancel, and trade to a write-ahead log (or message bus) for replay and audit, completely decoupled from the matching path itself.

This project doesn't implement that WAL (it's a different problem — sequential disk I/O and replay logic — and adding it would dilute the focus on the matching data structures), but the engine is structured so the `on_trade` / `on_order_update` callback hook already present in `MatchingEngine` is exactly where you'd attach it.

---

## 3. Heaps for Best Bid / Best Ask

**The requirement:** fetch the best bid and best ask in O(1), because every single incoming order needs to know this before deciding whether to match or rest.

**The naive alternative:** keep a sorted dict of price levels (e.g. `sortedcontainers.SortedDict`). Lookup is O(log N) and insertion is O(log N) — workable, but unnecessarily expensive when a heap gives you best-of in O(1) amortised.

**What's implemented:** two binary heaps:

- `_asks_heap` — a **min-heap** on `(price, seq)`, so the smallest ask price is always at index 0.
- `_bids_heap` — a **min-heap** on `(-price, seq)`, which simulates a max-heap. Python's `heapq` module only provides min-heap semantics, so negating the price is the standard trick to get the highest bid at the top.

**The deletion problem.** A heap supports O(log N) push and O(log N) pop-min, but does **not** support efficient arbitrary deletion — you can't cheaply remove "the level at $103.50" from the middle of a heap. Since price levels are created and destroyed constantly (every cancel of the last order at a level should remove that level), this is a real constraint.

**Solution: lazy deletion.** Instead of removing a stale heap entry immediately, the engine tracks a `_bid_seq[price]` / `_ask_seq[price]` dict mapping each live price to the sequence number of its most recent heap push. When `best_bid()` or `best_ask()` is called, `_clean_bid_heap()` / `_clean_ask_heap()` pops entries off the top of the heap whose sequence number doesn't match the live sequence for that price — entries that have been superseded or removed — until it finds a valid one.

This makes `best_bid` / `best_ask` **O(1) amortised**: each stale entry is popped at most once, and the amortised cost is absorbed across all the operations that created it.

---

## 4. The O(1) Cancellation Map

**The requirement:** cancel any resting order by ID in O(1), regardless of how deep in the book it is.

**The naive alternative:** search every price level for the order. O(N) in the worst case — and cancellation volume on real exchanges is often *higher* than new-order volume (cancel/replace is the dominant message type). An O(N) cancel is a non-starter.

**What's implemented:** `OrderBook._order_map: Dict[str, Tuple[DLLNode, price, side]]`

When an order is added to a price level's doubly linked list, the `DLLNode` returned by `DoublyLinkedList.append()` is stored directly in this dict alongside the order's price and side. Cancellation is then:

```
dict lookup (O(1)) → direct node pointer → DLL unlink (O(1))
```

No search, anywhere. This is the single most important optimisation in the engine, and it's only possible because of the next section.

---

## 5. The Doubly Linked List

**Why not a Python `list`?**

A Python list (array) supports O(1) append, but O(N) removal of an arbitrary middle element — it has to shift all subsequent elements left. A singly linked list supports O(1) removal *given a pointer to the previous node*, but still requires O(N) to find that predecessor.

**A doubly linked list** solves this: each node holds pointers to both its predecessor and successor, so unlinking it is exactly **three pointer reassignments**, regardless of where in the list it sits.

`engine/dll.py` implements this as an **intrusive** doubly linked list using `__slots__` for memory efficiency (a busy book can hold tens of thousands of nodes simultaneously):

| Operation | Complexity | Use |
|---|---|---|
| `append(data)` | **O(1)** | Enqueue new order at the tail (newest = last in time priority) |
| `remove(node)` | **O(1)** | Given a direct node pointer — powers O(1) cancellation |
| `popleft()` | **O(1)** | Dequeue from the head — always matches the *oldest* order first (FIFO / price-time priority) |

FIFO ordering falls out naturally from this structure: new orders are appended to the tail, matches consume from the head. No sorting, no keys — the list order *is* the time priority.

---

## 6. The Fenwick Tree

**The requirement:** answer "how much total volume exists between price $100 and $105?" without iterating every price level in that range.

**The naive alternative:** iterate every price level between `lo` and `hi`, summing volumes. O(R) where R is the number of levels in range — fine occasionally, expensive if risk systems or trading bots poll this continuously across many instruments.

**What's implemented:** a classic 1-indexed Binary Indexed Tree (`engine/fenwick.py`), indexed directly by price-in-cents.

Two independent trees are maintained — one for the bid side, one for the ask side — and updated incrementally:

```python
# On every order add:
fenwick.update(price, +remaining_qty)

# On every fill or cancel:
fenwick.update(price, -delta_qty)
```

A range query is then:

```python
range_sum(lo, hi) = prefix_sum(hi) - prefix_sum(lo - 1)
```

Both `update` and `prefix_sum` are **O(log N)** where N is the size of the price domain (not the number of active levels — the tree is a fixed-size array over `[1, max_price_cents]`, sized once at construction).

**Measured:** 754,138 range queries/sec — see [BENCHMARKS.md](../BENCHMARKS.md).

---

## 7. The Matching Algorithm

`engine/matching_engine.py` implements two code paths sharing a common core:

### Limit Orders — `_match_limit`

```
while order has remaining quantity AND order's price crosses the best opposite price:
    fill against current best price level via _fill_against_level()

if any remaining quantity:
    rest the order in the book at its limit price (OrderBook.add_limit_order)
```

### Market Orders — `_match_market`

```
while order has remaining quantity AND the opposite side has any liquidity:
    fill against current best price level via _fill_against_level()

if any remaining quantity:
    do NOT rest — mark as PARTIALLY_FILLED or REJECTED
```

Market orders never rest. "Fill what you can right now, discard the rest" is the correct real-world behaviour.

### `_fill_against_level` — The Shared Core

This function walks the price level's doubly linked list from the **head** (oldest order = highest time priority, FIFO):

```
for each resting order at the level:
    fill_qty = min(incoming.remaining, resting.remaining)
    emit Trade(price=level.price, quantity=fill_qty)
    update both orders' filled quantities and status
    if resting order fully filled: remove it from the book (O(1))
    if incoming order fully filled: stop
```

This single function simultaneously implements:
- **Partial fills** (both directions)
- **Price-time priority** (head of DLL = earliest arrival)
- **Multi-level sweeps** (called once per level in the outer while loop)

---

## 8. Concurrency Model

The matching engine is explicitly **single-threaded** by design.

`network/gateway.py` runs an `asyncio` event loop with:
- **N coroutines** — one per WebSocket connection — parsing inbound JSON and pushing parsed `Order` objects onto a single `asyncio.Queue`.
- **One coroutine** — `_order_processor` — that drains that queue and is the *only* code path that ever calls `MatchingEngine.submit()`.

Because `asyncio` is cooperative (only one coroutine executes at any instant, switching only at `await` points), this single-consumer pattern **guarantees the matching engine never needs a lock** — there is structurally only ever one writer at a time.

This mirrors the **single-writer principle** behind the LMAX Disruptor pattern used in real low-latency Java and C++ matching engines, adapted to Python's concurrency model rather than literally re-implementing a lock-free ring buffer.

> A lock-free ring buffer would not provide a meaningful speedup over `asyncio.Queue` under Python's GIL anyway, since Python bytecode execution is itself serialised. The right tool for Python's threading model is `asyncio`, not lock-free data structures.
