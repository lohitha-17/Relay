import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import type { TrendPoint } from '../lib/api'

export default function DeliveryTrendChart({ data }: { data: TrendPoint[] }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 10, right: 12, bottom: 0, left: -18 }}>
        <defs>
          <linearGradient id="deliveryFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#0d9b8a" stopOpacity={0.17} />
            <stop offset="100%" stopColor="#0d9b8a" stopOpacity={0} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke="#eef1f0" vertical={false} />
        <XAxis
          dataKey="date"
          tickFormatter={(value: string) =>
            new Date(`${value}T00:00:00`).toLocaleDateString('en', {
              month: 'short',
              day: 'numeric',
            })
          }
          tickLine={false}
          axisLine={false}
          tick={{ fill: '#9aa5a4', fontSize: 11 }}
          dy={10}
        />
        <YAxis
          allowDecimals={false}
          tickLine={false}
          axisLine={false}
          tick={{ fill: '#9aa5a4', fontSize: 11 }}
        />
        <Tooltip
          labelFormatter={(value) =>
            new Date(`${value}T00:00:00`).toLocaleDateString('en', {
              month: 'long',
              day: 'numeric',
            })
          }
          contentStyle={{
            border: '1px solid #e8edeb',
            borderRadius: 10,
            boxShadow: '0 8px 24px #172e2a12',
            fontSize: 12,
          }}
        />
        <Area
          type="monotone"
          dataKey="total"
          stroke="#0d9b8a"
          strokeWidth={2.5}
          fill="url(#deliveryFill)"
          activeDot={{ r: 4, fill: '#0d9b8a', stroke: '#fff', strokeWidth: 2 }}
        />
      </AreaChart>
    </ResponsiveContainer>
  )
}
