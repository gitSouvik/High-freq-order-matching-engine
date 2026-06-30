import React, { useMemo } from 'react'
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from 'recharts'

const fmtPrice = (cents) => (cents / 100).toFixed(2)

function buildDepthSeries(bids, asks) {
  // Bids: sorted high → low already; build cumulative from best bid downward
  let cum = 0
  const bidSeries = [...bids].map((b) => {
    cum += b.volume
    return { price: b.price / 100, bidDepth: cum }
  })
  cum = 0
  const askSeries = [...asks].map((a) => {
    cum += a.volume
    return { price: a.price / 100, askDepth: cum }
  })
  // Merge by price for a single x-axis (sparse, but recharts handles gaps)
  const merged = {}
  bidSeries.forEach((d) => { merged[d.price] = { ...merged[d.price], price: d.price, bidDepth: d.bidDepth } })
  askSeries.forEach((d) => { merged[d.price] = { ...merged[d.price], price: d.price, askDepth: d.askDepth } })
  return Object.values(merged).sort((a, b) => a.price - b.price)
}

export default function DepthChart({ book }) {
  const data = useMemo(() => buildDepthSeries(book.bids, book.asks), [book])

  return (
    <div className="panel">
      <div className="section-label">
        <span className="coord">[ 05 ]</span> CUMULATIVE DEPTH CHART
      </div>
      <div style={{ flex: 1, minHeight: 220, padding: '12px' }}>
        {data.length === 0 ? (
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', color: 'var(--color-text-dim)', padding: '40px 0', textAlign: 'center' }}>
            Awaiting order flow…
          </div>
        ) : (
          <ResponsiveContainer width="100%" height={220}>
            <AreaChart data={data} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="#E0E0E0" strokeDasharray="2 2" vertical={false} />
              <XAxis
                dataKey="price"
                tickFormatter={(v) => `$${v.toFixed(0)}`}
                tick={{ fontFamily: 'JetBrains Mono', fontSize: 10, fill: '#6B6B6B' }}
                axisLine={{ stroke: '#1A1A1A' }}
                tickLine={false}
              />
              <YAxis
                tick={{ fontFamily: 'JetBrains Mono', fontSize: 10, fill: '#6B6B6B' }}
                axisLine={{ stroke: '#1A1A1A' }}
                tickLine={false}
                width={40}
              />
              <Tooltip
                formatter={(value, name) => [value, name === 'bidDepth' ? 'Bid Depth' : 'Ask Depth']}
                labelFormatter={(v) => `$${v}`}
                contentStyle={{ fontFamily: 'JetBrains Mono', fontSize: 11, border: '1px solid #1A1A1A', borderRadius: 0 }}
              />
              <Area
                type="stepAfter"
                dataKey="bidDepth"
                stroke="#16A34A"
                fill="#16A34A"
                fillOpacity={0.12}
                strokeWidth={1.5}
                connectNulls
              />
              <Area
                type="stepBefore"
                dataKey="askDepth"
                stroke="#DC2626"
                fill="#DC2626"
                fillOpacity={0.12}
                strokeWidth={1.5}
                connectNulls
              />
            </AreaChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  )
}
