import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

export default function ReportChart({ data }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -18 }}>
        <CartesianGrid stroke="var(--line)" vertical={false} />
        <XAxis
          dataKey="day"
          tick={{ fill: 'var(--text-muted)', fontSize: 10 }}
          tickFormatter={(value) => value.slice(5)}
          axisLine={false}
          tickLine={false}
        />
        <YAxis allowDecimals={false} tick={{ fill: 'var(--text-muted)', fontSize: 10 }} axisLine={false} tickLine={false} />
        <Tooltip contentStyle={{ background: 'var(--panel-raised)', border: '1px solid var(--line)', borderRadius: 5, color: 'var(--text)', fontSize: 11 }} />
        <Area type="monotone" dataKey="present" name="Present" stroke="var(--green)" fill="var(--green-soft)" strokeWidth={2} />
        <Area type="monotone" dataKey="late" name="Late" stroke="var(--amber)" fill="var(--amber-soft)" strokeWidth={2} />
      </AreaChart>
    </ResponsiveContainer>
  )
}