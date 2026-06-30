# WebSocket API Reference

The gateway exposes a single WebSocket endpoint (default `ws://localhost:8765`). All messages are JSON objects with a top-level `type` field. No authentication or handshake is required in this reference implementation.

---

## Table of Contents

- [Connecting](#connecting)
- [Client → Server Messages](#client--server-messages)
  - [NEW_ORDER](#new_order)
  - [CANCEL_ORDER](#cancel_order)
  - [SUBSCRIBE](#subscribe)
  - [PING](#ping)
- [Server → Client Messages](#server--client-messages)
  - [ORDER_ACK](#order_ack)
  - [ORDER_UPDATE](#order_update)
  - [TRADE](#trade)
  - [L2_SNAPSHOT](#l2_snapshot)
  - [METRICS](#metrics)
  - [ERROR](#error)
  - [PONG](#pong)
- [Error Codes](#error-codes)
- [Code Examples](#code-examples)

---

## Connecting

```js
const ws = new WebSocket("ws://localhost:8765");
```

```python
import websockets
async with websockets.connect("ws://localhost:8765") as ws:
    ...
```

Once connected, you can immediately begin sending messages. The server does not require a handshake.

---

## Client → Server Messages

### `NEW_ORDER`

Submit a new limit or market order.

```json
{
  "type":       "NEW_ORDER",
  "trader_id":  "trader-abc123",
  "side":       "BID",
  "order_type": "LIMIT",
  "quantity":   100,
  "price":      10050
}
```

| Field | Type | Required | Notes |
|---|---|---|---|
| `type` | `"NEW_ORDER"` | Yes | |
| `trader_id` | string | No | Auto-generated server-side if omitted. Used to route `ORDER_UPDATE` messages back to you. |
| `side` | `"BID"` \| `"ASK"` | Yes | `BID` = buy, `ASK` = sell |
| `order_type` | `"LIMIT"` \| `"MARKET"` | Yes | |
| `quantity` | integer | Yes | Must be > 0 |
| `price` | integer (cents) | Required for `LIMIT`, omit for `MARKET` | e.g. `10050` = $100.50 |

**Response:** `ORDER_ACK` sent only to the submitting connection.

---

### `CANCEL_ORDER`

Cancel a resting order by its ID.

```json
{
  "type":     "CANCEL_ORDER",
  "order_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
}
```

| Field | Type | Required | Notes |
|---|---|---|---|
| `type` | `"CANCEL_ORDER"` | Yes | |
| `order_id` | string (UUID) | Yes | The `order_id` from the original `ORDER_ACK` |

**Response:** `ORDER_UPDATE` with `status: "CANCELLED"`, or `ERROR` with code `NOT_FOUND` if the order doesn't exist or is no longer active.

---

### `SUBSCRIBE`

Subscribe to a broadcast channel. You can subscribe to multiple channels on the same connection.

```json
{
  "type":    "SUBSCRIBE",
  "channel": "market_data"
}
```

| Channel | What you receive |
|---|---|
| `market_data` | `L2_SNAPSHOT` messages on a fixed interval (default: every 50ms) |
| `trades` | `TRADE` messages immediately after each match |

> **Note:** All connected clients automatically receive `METRICS` once per second regardless of subscription state.

---

### `PING`

Heartbeat. The server replies immediately with a `PONG`.

```json
{ "type": "PING" }
```

---

## Server → Client Messages

### `ORDER_ACK`

Sent to the submitting connection immediately after an order is processed, whether it matched, partially filled, or rested.

```json
{
  "type": "ORDER_ACK",
  "order": {
    "order_id":        "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
    "side":            "BID",
    "order_type":      "LIMIT",
    "price":           10050,
    "price_display":   "$100.50",
    "quantity":        100,
    "filled_quantity": 40,
    "remaining":       60,
    "status":          "PARTIALLY_FILLED",
    "timestamp_ns":    1719700000000000000,
    "trader_id":       "trader-abc123"
  }
}
```

**Possible `status` values after ACK:**

| Status | Meaning |
|---|---|
| `OPEN` | Order is resting in the book, no fills yet |
| `PARTIALLY_FILLED` | Order matched some quantity and the remainder is resting |
| `FILLED` | Order fully matched — nothing resting |
| `REJECTED` | Market order submitted to an empty book |

---

### `ORDER_UPDATE`

Sent whenever a resting order's status changes after its initial `ORDER_ACK` — most commonly when someone else's incoming order fills it, or when a cancel succeeds.

Same `order` shape as `ORDER_ACK`.

```json
{
  "type": "ORDER_UPDATE",
  "order": {
    "order_id":        "a1b2c3d4-...",
    "status":          "CANCELLED",
    "filled_quantity": 40,
    "remaining":       0,
    ...
  }
}
```

---

### `TRADE`

Broadcast to all connections subscribed to the `trades` channel immediately after a match.

```json
{
  "type": "TRADE",
  "trade": {
    "trade_id":      "t9e8d7c6-b5a4-3210-fedc-ba9876543210",
    "buy_order_id":  "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
    "sell_order_id": "f5e4d3c2-b1a0-9876-5432-10fedcba9876",
    "price":         10050,
    "price_display": "$100.50",
    "quantity":      40,
    "timestamp_ns":  1719700000000000000
  }
}
```

---

### `L2_SNAPSHOT`

Broadcast to all `market_data` subscribers on a fixed interval (default: 50ms). Contains the top 10 price levels on each side, sorted best-first.

```json
{
  "type":         "L2_SNAPSHOT",
  "timestamp_ns": 1719700000000000000,
  "bids": [
    { "price": 10050, "volume": 320, "orders": 4 },
    { "price": 10045, "volume": 150, "orders": 2 }
  ],
  "asks": [
    { "price": 10060, "volume": 200, "orders": 3 },
    { "price": 10065, "volume": 480, "orders": 6 }
  ],
  "best_bid": 10050,
  "best_ask": 10060,
  "spread":   10
}
```

> `bids` are sorted highest-first, `asks` lowest-first. Both are capped at 10 levels.
> All prices and spreads are in **cents**.

---

### `METRICS`

Broadcast to **all** connected clients once per second. Contains engine performance statistics since startup.

```json
{
  "type":              "METRICS",
  "uptime_s":          142.3,
  "orders_received":   18421,
  "orders_processed":  18421,
  "trades_generated":  9103,
  "throughput_ops":    129.5,
  "book_orders":       642,
  "count":             18421,
  "p50_us":            6.9,
  "p90_us":            23.1,
  "p99_us":            47.8,
  "p999_us":           79.2,
  "min_us":            2.1,
  "max_us":            310.4
}
```

| Field | Unit | Description |
|---|---|---|
| `uptime_s` | seconds | Time since gateway start |
| `throughput_ops` | orders/sec | Orders processed in the last second |
| `p50_us` – `p999_us` | microseconds | Per-order matching latency percentiles |
| `book_orders` | count | Number of live resting orders in the book |

---

### `ERROR`

```json
{
  "type":   "ERROR",
  "code":   "NOT_FOUND",
  "detail": "Order a1b2c3d4 not found or no longer active"
}
```

---

### `PONG`

```json
{
  "type":         "PONG",
  "timestamp_ns": 1719700000000000000
}
```

---

## Error Codes

| Code | Trigger |
|---|---|
| `PARSE_ERROR` | Malformed JSON — the message could not be decoded |
| `INVALID_ORDER` | Missing or invalid order field (e.g. `quantity: -5`) |
| `MISSING_FIELD` | Required field absent (e.g. no `order_id` on a cancel) |
| `NOT_FOUND` | Cancel target doesn't exist or is already inactive |
| `UNKNOWN_TYPE` | Unrecognised `type` value |
| `ENGINE_ERROR` | Unexpected internal error during matching |

---

## Code Examples

### Python — Place a limit order and wait for ACK

```python
import asyncio
import json
import websockets

async def main():
    async with websockets.connect("ws://localhost:8765") as ws:
        await ws.send(json.dumps({
            "type":       "NEW_ORDER",
            "side":       "BID",
            "order_type": "LIMIT",
            "quantity":   50,
            "price":      10000,   # $100.00
        }))
        ack = json.loads(await ws.recv())
        print(f"Order ID : {ack['order']['order_id']}")
        print(f"Status   : {ack['order']['status']}")
        print(f"Filled   : {ack['order']['filled_quantity']} / {ack['order']['quantity']}")

asyncio.run(main())
```

### Python — Subscribe to market data and trades

```python
import asyncio
import json
import websockets

async def main():
    async with websockets.connect("ws://localhost:8765") as ws:
        # Subscribe to both channels
        await ws.send(json.dumps({"type": "SUBSCRIBE", "channel": "market_data"}))
        await ws.send(json.dumps({"type": "SUBSCRIBE", "channel": "trades"}))

        async for raw in ws:
            msg = json.loads(raw)
            if msg["type"] == "L2_SNAPSHOT":
                bids = msg["bids"]
                asks = msg["asks"]
                print(f"Best Bid: {bids[0]['price'] / 100:.2f}  "
                      f"Best Ask: {asks[0]['price'] / 100:.2f}"
                      if bids and asks else "Empty book")
            elif msg["type"] == "TRADE":
                t = msg["trade"]
                print(f"TRADE  {t['quantity']} @ {t['price_display']}")

asyncio.run(main())
```

### JavaScript (Browser / Node.js) — Place a market sell order

```js
const ws = new WebSocket("ws://localhost:8765");

ws.onopen = () => {
  ws.send(JSON.stringify({
    type:       "NEW_ORDER",
    side:       "ASK",
    order_type: "MARKET",
    quantity:   25,
  }));
};

ws.onmessage = (event) => {
  const msg = JSON.parse(event.data);
  if (msg.type === "ORDER_ACK") {
    console.log("Order status:", msg.order.status);
    console.log("Filled:", msg.order.filled_quantity, "/", msg.order.quantity);
  }
};
```
