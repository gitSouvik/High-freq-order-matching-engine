"""
scripts/terminal_ui.py
───────────────────────
Lightweight terminal-based L2 order book visualizer — an alternative to the
React UI for environments without Node.js, or for a quick CLI demo.

Connects to the gateway's WebSocket, subscribes to market_data + trades, and
renders a live-updating table using `rich`.

Usage
─────
  pip install rich websockets
  python scripts/terminal_ui.py --url ws://localhost:8765
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections import deque

import websockets
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

console = Console()


def fmt_price(cents):
    return f"{cents / 100:.2f}" if cents is not None else "—"


class TerminalState:
    def __init__(self) -> None:
        self.bids = []
        self.asks = []
        self.best_bid = None
        self.best_ask = None
        self.spread = None
        self.trades = deque(maxlen=12)
        self.metrics = {}
        self.connected = False


def render(state: TerminalState) -> Group:
    # ── Order book table ─────────────────────────────────────────────────────
    book = Table(title="L2 ORDER BOOK", show_lines=False, expand=True)
    book.add_column("BID QTY", justify="right", style="green")
    book.add_column("BID", justify="right", style="bold green")
    book.add_column("ASK", justify="left", style="bold red")
    book.add_column("ASK QTY", justify="left", style="red")

    depth = max(len(state.bids), len(state.asks), 1)
    for i in range(min(depth, 10)):
        b = state.bids[i] if i < len(state.bids) else None
        a = state.asks[i] if i < len(state.asks) else None
        book.add_row(
            f"{b['volume']:,}" if b else "",
            fmt_price(b["price"]) if b else "",
            fmt_price(a["price"]) if a else "",
            f"{a['volume']:,}" if a else "",
        )

    spread_text = Text(
        f"  Best Bid: {fmt_price(state.best_bid)}   "
        f"Spread: {state.spread/100 if state.spread else '—'}   "
        f"Best Ask: {fmt_price(state.best_ask)}",
        style="bold yellow",
    )

    # ── Trade tape ───────────────────────────────────────────────────────────
    tape = Table(title="TRADE TAPE", expand=True)
    tape.add_column("PRICE", justify="right")
    tape.add_column("QTY", justify="right")
    tape.add_column("TIME", justify="right", style="dim")
    for t in state.trades:
        ts = time.strftime("%H:%M:%S", time.localtime(t["timestamp_ns"] / 1e9))
        tape.add_row(fmt_price(t["price"]), str(t["quantity"]), ts)

    # ── Metrics ──────────────────────────────────────────────────────────────
    m = state.metrics
    metrics_text = Text()
    metrics_text.append(f"  Throughput: ", style="dim")
    metrics_text.append(f"{m.get('throughput_ops', '—')} ops/s   ", style="bold cyan")
    metrics_text.append("p50: ", style="dim")
    metrics_text.append(f"{m.get('p50_us', '—')}µs   ", style="bold")
    metrics_text.append("p99: ", style="dim")
    metrics_text.append(f"{m.get('p99_us', '—')}µs   ", style="bold magenta")
    metrics_text.append("Live orders: ", style="dim")
    metrics_text.append(f"{m.get('book_orders', '—')}", style="bold")

    status = Text(
        f" {'● CONNECTED' if state.connected else '○ DISCONNECTED'} ",
        style="bold green" if state.connected else "bold red",
    )

    return Group(
        Panel(status, title="HFT Matching Engine — Terminal Console"),
        spread_text,
        book,
        metrics_text,
        tape,
    )


async def run(url: str) -> None:
    state = TerminalState()
    with Live(render(state), console=console, refresh_per_second=10) as live:
        while True:
            try:
                async with websockets.connect(url) as ws:
                    state.connected = True
                    await ws.send(json.dumps({"type": "SUBSCRIBE", "channel": "market_data"}))
                    await ws.send(json.dumps({"type": "SUBSCRIBE", "channel": "trades"}))
                    async for raw in ws:
                        msg = json.loads(raw)
                        if msg["type"] == "L2_SNAPSHOT":
                            state.bids = msg["bids"]
                            state.asks = msg["asks"]
                            state.best_bid = msg["best_bid"]
                            state.best_ask = msg["best_ask"]
                            state.spread = msg["spread"]
                        elif msg["type"] == "TRADE":
                            state.trades.appendleft(msg["trade"])
                        elif msg["type"] == "METRICS":
                            state.metrics = msg
                        live.update(render(state))
            except (ConnectionRefusedError, OSError):
                state.connected = False
                live.update(render(state))
                await asyncio.sleep(2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Terminal L2 Order Book Viewer")
    parser.add_argument("--url", default="ws://localhost:8765")
    args = parser.parse_args()
    try:
        asyncio.run(run(args.url))
    except KeyboardInterrupt:
        console.print("\n[bold]Disconnected.[/bold]")


if __name__ == "__main__":
    main()
