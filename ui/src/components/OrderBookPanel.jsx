import React, { useMemo } from 'react'

const fmtPrice = (cents) => (cents == null ? '—' : (cents / 100).toFixed(2))
const fmtQty = (q) => (q == null ? '—' : q.toLocaleString())

function Side({ label, rows, side, maxVolume }) {
  return (
    <div className={`book-side ${side}`}>
      <div className="book-header-row">
        <span>{side === 'bids' ? 'BID' : 'ASK'}</span>
        <span style={{ textAlign: 'right' }}>QTY</span>
        <span style={{ textAlign: 'right' }}>#</span>
      </div>
      {rows.length === 0 && (
        <div className="book-row" style={{ color: 'var(--color-text-dim)' }}>
          <span>—</span><span /><span />
        </div>
      )}
      {rows.map((r, i) => {
        const pct = maxVolume > 0 ? Math.min(100, (r.volume / maxVolume) * 100) : 0
        return (
          <div className="book-row" key={`${side}-${r.price}-${i}`}>
            <div className="depth-bar" style={{ width: `${pct}%` }} />
            <span className="price">{fmtPrice(r.price)}</span>
            <span className="qty">{fmtQty(r.volume)}</span>
            <span className="orders">{r.orders}</span>
          </div>
        )
      })}
    </div>
  )
}

export default function OrderBookPanel({ book }) {
  const maxVolume = useMemo(() => {
    const vols = [...book.bids, ...book.asks].map((r) => r.volume)
    return vols.length ? Math.max(...vols) : 0
  }, [book])

  return (
    <div className="panel">
      <div className="section-label">
        <span className="coord">[ 01 ]</span> L2 ORDER BOOK — TOP 10 LEVELS
      </div>
      <div className="book-wrap">
        <Side label="BID" rows={book.bids} side="bids" maxVolume={maxVolume} />
        <Side label="ASK" rows={book.asks} side="asks" maxVolume={maxVolume} />
        <div className="spread-row">
          <span>BEST BID <span className="value" style={{ color: 'var(--color-bid)' }}>{fmtPrice(book.best_bid)}</span></span>
          <span>SPREAD <span className="value">{book.spread != null ? (book.spread / 100).toFixed(2) : '—'}</span></span>
          <span>BEST ASK <span className="value" style={{ color: 'var(--color-ask)' }}>{fmtPrice(book.best_ask)}</span></span>
        </div>
      </div>
    </div>
  )
}
