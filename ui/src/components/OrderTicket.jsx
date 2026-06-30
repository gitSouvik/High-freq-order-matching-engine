import React, { useState } from 'react'

export default function OrderTicket({ sendOrder, lastAck }) {
  const [side, setSide] = useState('BID')
  const [orderType, setOrderType] = useState('LIMIT')
  const [price, setPrice] = useState('100.00')
  const [quantity, setQuantity] = useState('100')

  const handleSubmit = (e) => {
    e.preventDefault()
    const qty = parseInt(quantity, 10)
    if (!qty || qty <= 0) return
    const priceCents = orderType === 'LIMIT' ? Math.round(parseFloat(price) * 100) : undefined
    sendOrder(side, orderType, qty, priceCents)
  }

  return (
    <div className="panel">
      <div className="section-label">
        <span className="coord">[ 04 ]</span> ORDER TICKET — SUBMIT
      </div>
      <form className="ticket" onSubmit={handleSubmit}>
        <div className="toggle-group">
          <button type="button"
            className={`toggle-btn buy ${side === 'BID' ? 'active buy' : ''}`}
            onClick={() => setSide('BID')}>Buy</button>
          <button type="button"
            className={`toggle-btn sell ${side === 'ASK' ? 'active sell' : ''}`}
            onClick={() => setSide('ASK')}>Sell</button>
        </div>

        <div className="toggle-group">
          <button type="button"
            className={`toggle-btn ${orderType === 'LIMIT' ? 'active buy' : ''}`}
            onClick={() => setOrderType('LIMIT')}>Limit</button>
          <button type="button"
            className={`toggle-btn ${orderType === 'MARKET' ? 'active buy' : ''}`}
            onClick={() => setOrderType('MARKET')}>Market</button>
        </div>

        <div className="field-row">
          {orderType === 'LIMIT' && (
            <div className="field">
              <label>Price (USD)</label>
              <input type="number" step="0.01" value={price} onChange={(e) => setPrice(e.target.value)} />
            </div>
          )}
          <div className="field">
            <label>Quantity</label>
            <input type="number" step="1" value={quantity} onChange={(e) => setQuantity(e.target.value)} />
          </div>
        </div>

        <button type="submit" className="submit-btn">
          Submit {side === 'BID' ? 'Buy' : 'Sell'} Order
        </button>

        {lastAck && (
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: '10px', color: 'var(--color-text-dim)', marginTop: '4px' }}>
            Last: {lastAck.status} · {lastAck.side} {lastAck.remaining}/{lastAck.quantity} @ {lastAck.price_display}
          </div>
        )}
      </form>
    </div>
  )
}
