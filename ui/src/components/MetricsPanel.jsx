import React from 'react'

function Stat({ label, value, accent }) {
  return (
    <div className="stat-cell">
      <div className="label">{label}</div>
      <div className={`value ${accent ? 'accent' : ''}`}>{value}</div>
    </div>
  )
}

export default function MetricsPanel({ metrics }) {
  const m = metrics || {}
  return (
    <div className="panel">
      <div className="section-label">
        <span className="coord">[ 03 ]</span> ENGINE METRICS — LIVE
      </div>
      <div className="stat-grid">
        <Stat label="Throughput" value={m.throughput_ops ? `${m.throughput_ops.toLocaleString()}/s` : '—'} accent />
        <Stat label="Orders Processed" value={m.orders_processed?.toLocaleString() ?? '—'} />
        <Stat label="Trades Generated" value={m.trades_generated?.toLocaleString() ?? '—'} />
        <Stat label="p50 Latency" value={m.p50_us != null ? `${m.p50_us} µs` : '—'} />
        <Stat label="p99 Latency" value={m.p99_us != null ? `${m.p99_us} µs` : '—'} accent />
        <Stat label="p99.9 Latency" value={m.p999_us != null ? `${m.p999_us} µs` : '—'} />
        <Stat label="Live Book Orders" value={m.book_orders?.toLocaleString() ?? '—'} />
        <Stat label="Uptime" value={m.uptime_s != null ? `${m.uptime_s}s` : '—'} />
        <Stat label="Orders Received" value={m.orders_received?.toLocaleString() ?? '—'} />
      </div>
    </div>
  )
}
