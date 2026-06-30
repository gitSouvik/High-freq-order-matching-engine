import React from 'react'

const fmtPrice = (cents) => (cents / 100).toFixed(2)
const fmtTime = (ns) => {
  const ms = Number(ns) / 1e6
  const d = new Date(ms)
  return d.toLocaleTimeString('en-US', { hour12: false }) + '.' + String(d.getMilliseconds()).padStart(3, '0')
}

export default function TradeTape({ trades }) {
  return (
    <div className="panel">
      <div className="section-label">
        <span className="coord">[ 02 ]</span> TRADE TAPE — LIVE EXECUTIONS
      </div>
      <div className="tape">
        <div className="tape-row" style={{ color: 'var(--color-text-dim)', fontSize: '10px' }}>
          <span>PRICE</span><span style={{textAlign:'right'}}>QTY</span><span style={{textAlign:'right'}}>SIDE</span><span style={{textAlign:'right'}}>TIME</span>
        </div>
        {trades.length === 0 && (
          <div className="tape-row" style={{ color: 'var(--color-text-dim)' }}>
            <span>Waiting for trades…</span><span /><span /><span />
          </div>
        )}
        {trades.map((t) => (
          <div className="tape-row" key={t.trade_id}>
            <span>{fmtPrice(t.price)}</span>
            <span className="qty">{t.quantity}</span>
            <span className="side-buy" style={{ textAlign: 'right' }}>FILL</span>
            <span className="time">{fmtTime(t.timestamp_ns)}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
