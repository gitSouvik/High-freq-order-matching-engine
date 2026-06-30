import React from 'react'
import { useEngineSocket } from './useEngineSocket.js'
import OrderBookPanel from './components/OrderBookPanel.jsx'
import TradeTape from './components/TradeTape.jsx'
import MetricsPanel from './components/MetricsPanel.jsx'
import OrderTicket from './components/OrderTicket.jsx'
import DepthChart from './components/DepthChart.jsx'

const WS_URL = import.meta.env.VITE_WS_URL || 'ws://localhost:8765'

export default function App() {
  const { connected, book, trades, metrics, lastAck, sendOrder } = useEngineSocket(WS_URL)

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-brand">
          <div className="mark" />
          <h1>HFT Matching Engine — L2 Console</h1>
        </div>
        <div className="topbar-status">
          <span className={`status-dot ${connected ? 'connected' : 'disconnected'}`} />
          {connected ? 'CONNECTED' : 'RECONNECTING…'}
          <span className="grid-motif">
            {Array.from({ length: 16 }).map((_, i) => <span key={i} />)}
          </span>
        </div>
      </header>

      <main className="main-grid">
        <OrderBookPanel book={book} />
        <MetricsPanel metrics={metrics} />
        <DepthChart book={book} />
        <div style={{ display: 'flex', flexDirection: 'column' }}>
          <OrderTicket sendOrder={sendOrder} lastAck={lastAck} />
          <TradeTape trades={trades} />
        </div>
      </main>

      <footer className="footer">
        <span>WS: {WS_URL}</span>
        <span>O(1) cancel · O(log N) match · Fenwick range queries</span>
      </footer>
    </div>
  )
}
