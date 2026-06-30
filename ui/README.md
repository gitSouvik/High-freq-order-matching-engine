# L2 Order Book Console (React)

Real-time visualizer for the matching engine's WebSocket feed — built with React 18 + Vite + Recharts.

## Design language

White background, single orange (`#F97316`) accent, 1px sharp borders, zero border-radius, `JetBrains Mono` for data/labels and `Inter` for body text. Coordinate-style section labels (`[ 01 ]`, `[ 02 ]`...) order the panels the way a schematic would, rather than decorating them. Bid/ask depth bars and the cumulative depth chart are the only places color carries meaning (green = bid, red = ask) — everything else stays monochrome so the market data reads clearly at a glance.

## Run it

```bash
npm install
npm run dev
```

Open `http://localhost:5173`. The console connects to `ws://localhost:8765` by default — start the gateway first:

```bash
# from the repo root
python -m network.gateway --port 8765
```

To point the UI at a different gateway URL, set `VITE_WS_URL`:

```bash
VITE_WS_URL=ws://your-host:8765 npm run dev
```

## What's on screen

| Panel | Source |
|---|---|
| `[01] L2 ORDER BOOK` | Top 10 bid/ask levels, with depth bars sized relative to the deepest level on screen |
| `[02] TRADE TAPE` | Live fills as they happen, newest first |
| `[03] ENGINE METRICS` | Throughput and p50/p99 latency, broadcast by the gateway once per second |
| `[04] ORDER TICKET` | Submit a real limit or market order to the live engine |
| `[05] DEPTH CHART` | Cumulative bid/ask depth, built client-side from the L2 snapshot |

## Build for production

```bash
npm run build
npm run preview
```

Output lands in `ui/dist/` — deployable as a static site (the WebSocket connection happens client-side, so any static host works as long as it can reach your gateway).
