import { Bar, BarChart, CartesianGrid, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"
import { formatMoney } from "@/lib/format"
import type { ChartBlock } from "./blocks"

const colors = ["#343990", "#735bbb", "#38788f", "#aa5377", "#4c7c53"]

export function ResponseChart({ block }: { block: ChartBlock }) {
  const data = block.points.map(({ label, value }, index) => ({
    label, value: Number(value), fill: colors[index % colors.length],
  }))
  const display = (value: number) => block.unit === "AED" ? formatMoney(value) : value + (block.unit === "%" ? "%" : "")
  const Plot = block.kind === "line" ? LineChart : BarChart
  const tooltip = <Tooltip formatter={(value) => display(Number(value))} />
  return <figure className="assistant-chart">
    <figcaption>{block.title}{block.unit === "AED" && " · AED"}</figcaption>
    <ResponsiveContainer width="100%" height={205}>
      {block.kind === "donut"
        ? <PieChart>{tooltip}<Pie data={data} dataKey="value" nameKey="label" innerRadius={52} outerRadius={86} isAnimationActive={false} /></PieChart>
        : <Plot data={data}>
          <CartesianGrid vertical={false} stroke="#e3e7f0" />
          <XAxis dataKey="label" minTickGap={24} tick={{ fontSize: 11 }} />
          <YAxis width={58} tick={{ fontSize: 11 }} />
          {tooltip}
          {block.kind === "line"
            ? <Line dataKey="value" stroke="#343990" strokeWidth={3} isAnimationActive={false} />
            : <Bar dataKey="value" fill="#343990" radius={[4, 4, 0, 0]} isAnimationActive={false} />}
        </Plot>}
    </ResponsiveContainer>
    <details><summary>Chart values</summary><dl className="assistant-chart-values">
      {data.map(({ label, value }, index) => <div key={index}><dt>{label}</dt><dd>{display(value)}</dd></div>)}
    </dl></details>
  </figure>
}
