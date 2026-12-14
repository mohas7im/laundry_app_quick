import { useState } from "react"
import { Database } from "lucide-react"
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import { Button } from "@/components/ui/button"
import { formatMoney, shopDateFormat } from "@/lib/format"
import type { Chart, Coverage } from "./api"

const stamp = shopDateFormat({ hour: "2-digit", minute: "2-digit", hour12: false })
const day = shopDateFormat({ day: "numeric", month: "short" })
const hour = shopDateFormat({ hour: "numeric", minute: "2-digit" })

export function Source({ coverage, as_of, coverage_note, period, data_source }: Coverage & {
  period?: string; data_source?: "live" | "test"
}) {
  return (
    <p className="assistant-source">
      <Database aria-hidden="true" />{data_source === "live" ? "Live data" : "Test data"} · {coverage.join(", ") || "No branches recorded"} · updated {stamp.format(new Date(as_of))}
      {(period || coverage_note) && <small>{[period, coverage_note].filter(Boolean).join(" · ")}</small>}
    </p>
  )
}

export function SalesChart({ chart, showSource, dataSource }: { chart: Chart; showSource: boolean; dataSource?: "live" | "test" }) {
  const [kind, setKind] = useState<"line" | "bar">("line")
  const Plot = kind === "line" ? LineChart : BarChart
  const data = chart.data.points.map((point) => ({
    date: (chart.data.granularity === "hour" ? hour : day).format(new Date(point.date)), sales: Number(point.sales),
  }))
  return <figure className="assistant-chart">
    <figcaption>Sales trend · AED</figcaption>
    <div className="assistant-controls">
      <Button size="sm" variant={kind === "line" ? "default" : "outline"} aria-pressed={kind === "line"} onClick={() => setKind("line")}>Line</Button>
      <Button size="sm" variant={kind === "bar" ? "default" : "outline"} aria-pressed={kind === "bar"} onClick={() => setKind("bar")}>Bar</Button>
    </div>
    <ResponsiveContainer width="100%" height={190}>
      <Plot data={data}>
        <CartesianGrid vertical={false} stroke="#e3e7f0" />
        <XAxis dataKey="date" minTickGap={30} tick={{ fontSize: 11 }} />
        <YAxis width={55} tick={{ fontSize: 11 }} />
        <Tooltip formatter={(value) => formatMoney(Number(value))} />
        {kind === "line" ? <Line dataKey="sales" name="Sales" type="monotone" stroke="#373d8d" strokeWidth={3} dot={data.length < 9} />
          : <Bar dataKey="sales" name="Sales" fill="#373d8d" radius={[5, 5, 0, 0]} />}
      </Plot>
    </ResponsiveContainer>
    {showSource && <Source {...chart} data_source={dataSource} />}
  </figure>
}
