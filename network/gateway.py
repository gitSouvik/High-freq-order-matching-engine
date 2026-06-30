"""
network/gateway.py
──────────────────
asyncio WebSocket gateway for the HFT matching engine.

Architecture
────────────

   ┌──────────────────────────────────────────────────────┐
   │                    Event Loop                         │
   │                                                       │
   │  WebSocket Server (websockets lib)                    │
   │   └─ _handle_client()  ── per connection coroutine   │
   │         │ parses inbound messages                     │
   │         └─► order_queue  (asyncio.Queue)              │
   │                  │                                    │
   │  _order_processor()  ── single task                  │
   │         │ drains order_queue                          │
   │         └─► MatchingEngine.submit() / .cancel()      │
   │               │ synchronous, lock-free on this thread │
   │               └─► notifies affected WebSocket clients │
   │                                                       │
   │  _l2_broadcaster()  ── single task (50 ms cadence)   │
   │         └─► sends L2_SNAPSHOT to all market_data subs│
   │                                                       │
   │  _metrics_broadcaster() ── 1 s cadence               │
   │         └─► sends METRICS to all connected clients    │
   └──────────────────────────────────────────────────────┘

All matching logic runs in a single coroutine (_order_processor) — no
mutex is needed because asyncio is cooperative and only one coroutine runs
at a time.  This mimics the Disruptor pattern's single-writer principle in
Python's async model.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Dict, Optional, Set

try:
    import websockets
except ImportError:
    raise ImportError("Run: pip install websockets")

# websockets >= 13 renamed the connection type and dropped the `path` arg
# from the handler signature. We type-hint loosely against the public
# `websockets.ServerConnection` alias (added in 13.0) so this gateway works
# against the modern asyncio-based implementation without relying on the
# deprecated `websockets.server.WebSocketServerProtocol` legacy class.
WebSocketConnection = getattr(websockets, "ServerConnection", "websockets.WebSocketServerProtocol")

from engine.matching_engine import MatchingEngine
from engine.order import Order, OrderSide, OrderType
from network.protocol import (
    MsgType,
    error_msg,
    l2_snapshot_msg,
    metrics_msg,
    order_ack,
    order_update,
    parse_message,
    pong_msg,
    trade_msg,
)

log = logging.getLogger("hft.gateway")


# ─────────────────────────── Gateway ─────────────────────────────────────────

class Gateway:
    """
    WebSocket gateway that fronts the matching engine.

    Parameters
    ----------
    host : str   Bind address. Default "0.0.0.0".
    port : int   WebSocket port. Default 8765.
    l2_interval  : float   Seconds between L2 snapshots. Default 0.05 (50 ms).
    metrics_interval : float  Seconds between metrics broadcasts. Default 1.0.
    """

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 8765,
        l2_interval: float = 0.05,
        metrics_interval: float = 1.0,
        max_price_cents: int = 100_000,
    ) -> None:
        self.host = host
        self.port = port
        self.l2_interval = l2_interval
        self.metrics_interval = metrics_interval

        # Single matching engine instance
        self.engine = MatchingEngine(max_price_cents=max_price_cents)

        # Register callbacks so the engine pushes events back to us
        self.engine.on_trade        = self._on_trade
        self.engine.on_order_update = self._on_order_update

        # WebSocket client registries
        self._all_clients:         Set[WebSocketConnection] = set()
        self._market_data_clients: Set[WebSocketConnection] = set()
        self._trades_clients:      Set[WebSocketConnection] = set()
        # trader_id → websocket (for targeted order updates)
        self._trader_sockets: Dict[str, WebSocketConnection] = {}

        # Order queue: inbound messages from WebSocket handlers → processor
        self._order_queue: asyncio.Queue = asyncio.Queue()

        # Trade/order-update queues for async broadcasting
        self._trade_queue: asyncio.Queue = asyncio.Queue()
        self._update_queue: asyncio.Queue = asyncio.Queue()

        # Stats
        self._orders_received: int = 0
        self._start_time: float = time.time()

    # ── Entry point ───────────────────────────────────────────────────────────

    async def start(self) -> None:
        """Start the WebSocket server and all background tasks."""
        log.info("Starting HFT gateway on ws://%s:%d", self.host, self.port)
        async with websockets.serve(self._handle_client, self.host, self.port):
            await asyncio.gather(
                self._order_processor(),
                self._trade_broadcaster(),
                self._l2_broadcaster(),
                self._metrics_broadcaster(),
            )

    # ── WebSocket handler (per-client) ────────────────────────────────────────

    async def _handle_client(self, ws: WebSocketConnection, *_legacy_path) -> None:
        # websockets < 13 invoked the handler as (ws, path); 13+ calls it
        # with just (ws). Accepting *_legacy_path keeps both working.
        self._all_clients.add(ws)
        trader_id: Optional[str] = None
        log.info("Client connected: %s", ws.remote_address)
        try:
            async for raw in ws:
                try:
                    msg = parse_message(raw)
                except ValueError as exc:
                    await ws.send(error_msg("PARSE_ERROR", str(exc)))
                    continue

                mtype = msg.get("type")

                if mtype == MsgType.NEW_ORDER:
                    trader_id = msg.get("trader_id") or str(uuid.uuid4())
                    self._trader_sockets[trader_id] = ws
                    await self._enqueue_new_order(ws, msg, trader_id)

                elif mtype == MsgType.CANCEL_ORDER:
                    await self._enqueue_cancel(ws, msg)

                elif mtype == MsgType.SUBSCRIBE:
                    channel = msg.get("channel", "")
                    if channel == "market_data":
                        self._market_data_clients.add(ws)
                        log.debug("Client subscribed to market_data")
                    elif channel == "trades":
                        self._trades_clients.add(ws)
                        log.debug("Client subscribed to trades")

                elif mtype == MsgType.PING:
                    await ws.send(pong_msg())

                else:
                    await ws.send(error_msg("UNKNOWN_TYPE", f"Unknown type: {mtype}"))

        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            self._all_clients.discard(ws)
            self._market_data_clients.discard(ws)
            self._trades_clients.discard(ws)
            if trader_id:
                self._trader_sockets.pop(trader_id, None)
            log.info("Client disconnected: %s", ws.remote_address)

    # ── Order enqueue helpers ─────────────────────────────────────────────────

    async def _enqueue_new_order(
        self,
        ws: WebSocketConnection,
        msg: dict,
        trader_id: str,
    ) -> None:
        try:
            side  = OrderSide(msg["side"])
            otype = OrderType(msg["order_type"])
            qty   = int(msg["quantity"])
            price = int(msg["price"]) if "price" in msg else None
        except (KeyError, ValueError) as exc:
            await ws.send(error_msg("INVALID_ORDER", str(exc)))
            return

        order = Order(
            order_id=msg.get("order_id") or str(uuid.uuid4()),
            side=side,
            order_type=otype,
            quantity=qty,
            price=price,
            trader_id=trader_id,
        )
        self._orders_received += 1
        await self._order_queue.put(("new", order, ws))

    async def _enqueue_cancel(
        self,
        ws: WebSocketConnection,
        msg: dict,
    ) -> None:
        order_id = msg.get("order_id")
        if not order_id:
            await ws.send(error_msg("MISSING_FIELD", "order_id required"))
            return
        await self._order_queue.put(("cancel", order_id, ws))

    async def _safe_send(self, ws: WebSocketConnection, message: str) -> None:
        """
        Send *message* to *ws*, silently dropping it if the socket has
        already closed.

        We deliberately avoid checking a `.closed` attribute before sending:
        that attribute's name and availability differs between websockets
        library versions (legacy `WebSocketServerProtocol` vs. the modern
        13+ `ServerConnection`), and the check itself is racy — a socket can
        close between the check and the send. Catching ConnectionClosed is
        correct on every version and isn't subject to that race.
        """
        try:
            await ws.send(message)
        except websockets.exceptions.ConnectionClosed:
            pass

    # ── Core processor ────────────────────────────────────────────────────────

    async def _order_processor(self) -> None:
        """
        Single-consumer coroutine: drains _order_queue and calls the engine.

        All engine calls happen in this single coroutine — no locks needed.
        """
        while True:
            item = await self._order_queue.get()
            action = item[0]

            if action == "new":
                _, order, ws = item
                try:
                    trades = self.engine.submit(order)
                    await self._safe_send(ws, order_ack(order.to_dict()))
                except Exception as exc:
                    log.exception("Engine error on NEW_ORDER")
                    await self._safe_send(ws, error_msg("ENGINE_ERROR", str(exc)))

            elif action == "cancel":
                _, order_id, ws = item
                cancelled = self.engine.cancel(order_id)
                if cancelled:
                    await self._safe_send(ws, order_update(cancelled.to_dict()))
                else:
                    await self._safe_send(
                        ws, error_msg("NOT_FOUND", f"Order {order_id} not found")
                    )

    # ── Callbacks from MatchingEngine ─────────────────────────────────────────

    def _on_trade(self, trade) -> None:
        """Called synchronously by the engine after each trade."""
        asyncio.get_event_loop().call_soon_threadsafe(
            self._trade_queue.put_nowait, trade
        )

    def _on_order_update(self, order) -> None:
        asyncio.get_event_loop().call_soon_threadsafe(
            self._update_queue.put_nowait, order
        )

    # ── Broadcast tasks ───────────────────────────────────────────────────────

    async def _trade_broadcaster(self) -> None:
        """Drain _trade_queue and push to subscribers."""
        while True:
            trade = await self._trade_queue.get()
            msg = trade_msg(trade.to_dict())
            dead = set()
            for ws in list(self._trades_clients):
                try:
                    await ws.send(msg)
                except Exception:
                    dead.add(ws)
            self._trades_clients -= dead

    async def _l2_broadcaster(self) -> None:
        """Broadcast an L2 order-book snapshot every l2_interval seconds."""
        while True:
            await asyncio.sleep(self.l2_interval)
            if not self._market_data_clients:
                continue
            snapshot = self.engine.book.get_l2_snapshot(depth=10)
            msg = l2_snapshot_msg(snapshot)
            dead = set()
            for ws in list(self._market_data_clients):
                try:
                    await ws.send(msg)
                except Exception:
                    dead.add(ws)
            self._market_data_clients -= dead

    async def _metrics_broadcaster(self) -> None:
        """Broadcast engine metrics every second to all connected clients."""
        while True:
            await asyncio.sleep(self.metrics_interval)
            elapsed = time.time() - self._start_time
            latency = self.engine.latency_percentiles()
            msg = metrics_msg({
                "uptime_s":       round(elapsed, 1),
                "orders_received": self._orders_received,
                "orders_processed": self.engine.orders_processed,
                "trades_generated": self.engine.trades_generated,
                "throughput_ops":   round(self.engine.orders_processed / max(elapsed, 1), 1),
                "book_orders":      self.engine.book.order_count(),
                **latency,
            })
            dead = set()
            for ws in list(self._all_clients):
                try:
                    await ws.send(msg)
                except Exception:
                    dead.add(ws)
            self._all_clients -= dead


# ── CLI entrypoint ────────────────────────────────────────────────────────────

def main() -> None:
    import argparse
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser(description="HFT Order Matching Engine")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--l2-interval", type=float, default=0.05)
    args = parser.parse_args()

    gateway = Gateway(host=args.host, port=args.port, l2_interval=args.l2_interval)
    asyncio.run(gateway.start())


if __name__ == "__main__":
    main()
