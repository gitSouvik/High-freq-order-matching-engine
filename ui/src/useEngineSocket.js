import { useEffect, useRef, useState, useCallback } from 'react'

/**
 * useEngineSocket
 * ────────────────
 * Manages a single WebSocket connection to the matching engine gateway.
 * Subscribes to market_data + trades channels and exposes live state plus
 * a `sendOrder` / `cancelOrder` API for the order ticket.
 */
export function useEngineSocket(url = 'ws://localhost:8765') {
  const wsRef = useRef(null)
  const [connected, setConnected] = useState(false)
  const [book, setBook] = useState({ bids: [], asks: [], best_bid: null, best_ask: null, spread: null })
  const [trades, setTrades] = useState([])
  const [metrics, setMetrics] = useState(null)
  const [lastAck, setLastAck] = useState(null)
  const traderId = useRef(`trader-${Math.random().toString(36).slice(2, 9)}`)

  useEffect(() => {
    let cancelled = false
    let reconnectTimer

    const connect = () => {
      const ws = new WebSocket(url)
      wsRef.current = ws

      ws.onopen = () => {
        if (cancelled) return
        setConnected(true)
        ws.send(JSON.stringify({ type: 'SUBSCRIBE', channel: 'market_data' }))
        ws.send(JSON.stringify({ type: 'SUBSCRIBE', channel: 'trades' }))
      }

      ws.onmessage = (event) => {
        const msg = JSON.parse(event.data)
        switch (msg.type) {
          case 'L2_SNAPSHOT':
            setBook({
              bids: msg.bids || [],
              asks: msg.asks || [],
              best_bid: msg.best_bid,
              best_ask: msg.best_ask,
              spread: msg.spread,
            })
            break
          case 'TRADE':
            setTrades((prev) => [msg.trade, ...prev].slice(0, 50))
            break
          case 'METRICS':
            setMetrics(msg)
            break
          case 'ORDER_ACK':
          case 'ORDER_UPDATE':
            setLastAck(msg.order)
            break
          default:
            break
        }
      }

      ws.onclose = () => {
        if (cancelled) return
        setConnected(false)
        reconnectTimer = setTimeout(connect, 1500)
      }

      ws.onerror = () => {
        ws.close()
      }
    }

    connect()
    return () => {
      cancelled = true
      clearTimeout(reconnectTimer)
      wsRef.current?.close()
    }
  }, [url])

  const sendOrder = useCallback((side, orderType, quantity, price) => {
    const ws = wsRef.current
    if (!ws || ws.readyState !== WebSocket.OPEN) return
    const payload = {
      type: 'NEW_ORDER',
      trader_id: traderId.current,
      side,
      order_type: orderType,
      quantity,
    }
    if (orderType === 'LIMIT') payload.price = price
    ws.send(JSON.stringify(payload))
  }, [])

  const cancelOrder = useCallback((orderId) => {
    const ws = wsRef.current
    if (!ws || ws.readyState !== WebSocket.OPEN) return
    ws.send(JSON.stringify({ type: 'CANCEL_ORDER', order_id: orderId }))
  }, [])

  return { connected, book, trades, metrics, lastAck, sendOrder, cancelOrder, traderId: traderId.current }
}
