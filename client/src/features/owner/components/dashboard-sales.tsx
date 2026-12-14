import { useId, useState, type PointerEvent } from "react"
import { BarChart3Icon, CalendarDaysIcon, CreditCardIcon, ShirtIcon, TriangleIcon } from "lucide-react"
import { formatMoney, shopDateFormat } from "@/lib/format"
import type { Dashboard, Period, Point } from "../dashboard-api"
import { amount, count, day, diff, month, shortMonth } from "../dashboard-format"
import { CardHeading, DrumDecoration, IconTile } from "./dashboard-shared"

const labels = { today: "Today", week: "This week", month: "This month" }
const previous = { today: "last_weekday", week: "last_week", month: "last_month" } as const
const hour = shopDateFormat({ hour: "numeric", hour12: true }).format
const weekday = shopDateFormat({ weekday: "long" }).format
const shortDate = shopDateFormat({ weekday: "short", day: "numeric", month: "short" }).format
const compact = new Intl.NumberFormat("en-AE", { notation: "compact", maximumFractionDigits: 1 }).format

function smooth(points: number[][]) {
  return points.slice(1).reduce((path, next, index) => {
    const start = points[index]
    const before = points[index - 1] ?? start
    const after = points[index + 2] ?? next
    const first = start.map((v, axis) => v + (next[axis] - before[axis]) / 6)
    const second = next.map((v, axis) => v - (after[axis] - start[axis]) / 6)
    return path + " C" + first.join(",") + " " + second.join(",") + " " + next.join(",")
  }, "M" + points[0].join(","))
}

function AreaChart({ series, period }: { series: Point[]; period: Period }) {
  const gradient = useId()
  const [focused, setFocused] = useState<number | null>(null)
  const values = series.map((point) => Number(point.sales))
  const trend = values.length > 12 ? values.map((_, i) => {
    const nearby = values.slice(Math.max(0, i - 1), i + 2)
    return nearby.reduce((sum, value) => sum + value, 0) / nearby.length
  }) : values
  const high = Math.max(...trend)
  const low = Math.min(...trend)
  const spread = high - low || Math.max(high, 1)
  const points = trend.map((v, i) => [
    trend.length === 1 ? 300 : 8 + i * 584 / (trend.length - 1),
    140 * (1 - (v - low + 1.1 * spread) / (2.35 * spread)),
  ])
  const selected = focused ?? points.length - 1
  const [x, y] = points[selected]
  const line = smooth(points)
  const tick = (index: number) => (period === "today" ? hour : day)(new Date(series[index].date))
  const axis = [tick(0), tick(Math.floor(points.length / 2)), period === "today" ? tick(points.length - 1) : "Today"]
  const move = (event: PointerEvent<HTMLDivElement>) => {
    const rect = event.currentTarget.getBoundingClientRect()
    setFocused(Math.max(0, Math.min(points.length - 1, Math.round((event.clientX - rect.left) / rect.width * (points.length - 1)))))
  }

  return <>
    <div className="area" role="group" aria-label="Sales chart, use arrow keys to explore" tabIndex={0}
      onPointerDown={move} onPointerMove={move} onPointerLeave={() => setFocused(null)}
      onFocus={() => setFocused(points.length - 1)} onBlur={() => setFocused(null)}
      onKeyDown={(event) => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return
        event.preventDefault()
        setFocused(Math.max(0, Math.min(points.length - 1, selected + (event.key === "ArrowLeft" ? -1 : 1))))
      }}>
      <svg viewBox="0 0 600 140" preserveAspectRatio="none" aria-hidden="true">
        <defs><linearGradient id={gradient} x2="0" y2="1"><stop stopColor="#48A0D0" stopOpacity=".55" />
          <stop offset="1" stopColor="#48A0D0" stopOpacity="0" /></linearGradient></defs>
        {[35, 70, 105].map((tick) => <line key={tick} x2="600" y1={tick} y2={tick} stroke="white" strokeOpacity=".06" />)}
        <path d={line + " L" + points.at(-1)?.[0] + ",140 L" + points[0][0] + ",140 Z"} fill={"url(#" + gradient + ")"} />
        <path d={line} fill="none" stroke="#7CC4EA" strokeWidth="3" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
        {focused !== null && <line x1={x} x2={x} y2="140" stroke="#fff" strokeOpacity=".35" strokeDasharray="3 4" />}
      </svg>
      <span className="dot" style={{ left: x / 6 + "%", top: y / 1.4 + "%" }} />
      <output className={"tip" + (focused === null ? "" : " on")} style={{ left: "clamp(84px, " + x / 6 + "%, 100% - 84px)" }}>
        {tick(selected)} · {formatMoney(series[selected].sales)}
      </output>
    </div>
    <div className="xax">{axis.map((label, i) => <span key={i}>{label}</span>)}</div>
  </>
}

export function SalesHero({ data, period, select, span, showPeriodTotals = false }: {
  data: Dashboard; period: Period; select: (period: Period) => void; span: string; showPeriodTotals?: boolean
}) {
  const current = data.periods[period]
  const prior = data.periods[previous[period]]
  const until = new Date(current.until)
  const change = diff(current.sales, prior.sales)
  const comparison = period === "today" ? "last " + weekday(new Date(prior.until)) + " at this time"
    : period === "week" ? "last week at this point" : "the same days in " + month(new Date(prior.from))
  const range = period === "today" ? day(until) : day(new Date(current.from)) + " – " + day(until)
  return <article className={"hero " + span}>
    <DrumDecoration inner={span === "s8"} />
    {Array.from({ length: 6 }, (_, i) => <span key={i} className="bub" aria-hidden="true" style={{
      width: 6 + i * 2, height: 6 + i * 2, right: 16 + i * 22, bottom: -20,
      animationDuration: 7 + i + "s", animationDelay: -i * 2 + "s",
    }} />)}
    <div className="seg" role="group" aria-label="Period">
      {(Object.keys(labels) as Period[]).map((key) => (
        <button type="button" key={key} aria-pressed={key === period} onClick={() => select(key)}>
          {labels[key]}
          {showPeriodTotals && <span className="period-total num">{formatMoney(data.periods[key].sales)}</span>}
        </button>
      ))}
    </div>
    <div className="hl">{period === "today" ? "Today so far" : period === "week" ? "This week" : "Sales"} · {range}</div>
    <div className="amt num"><small>AED</small>{amount(current.sales)}</div>
    <span className={"pct " + (!change ? "flat" : change > 0 ? "up" : "down")}>
      {change === null ? "No sales in the comparison period" : change === 0 ? "● Same as " + comparison
        : (change > 0 ? "▲ " : "▼ ") + Math.abs(change) + "% vs " + comparison}
    </span>
    <AreaChart key={period} series={data.charts[period]} period={period} />
    <div className="trio">
      <div><b className="num">{count(current.orders)}</b><span>Orders</span></div>
      <div><b className="num">{amount(current.average_order)}</b><span>AED per order</span></div>
      <div><b className="num">{count(current.customers)}</b><span>Customers</span></div>
    </div>
  </article>
}

const paymentLabels: Record<string, string> = { card: "Card", cash: "Cash", bank: "Bank transfer",
  on_account: "On account", on_collection: "Pay on collection", pending: "Pay later" }
const paymentColors: Record<string, string> = { card: "#2E3278", cash: "#48A0D0", bank: "#5A5FB0",
  on_account: "#6CB6DE", on_collection: "#2BA37A", pending: "#E39B2F" }

function Payments({ payments }: { payments: Dashboard["charts"]["payments"] }) {
  const rows = [...payments].sort((a, b) => Object.keys(paymentLabels).indexOf(a.method) - Object.keys(paymentLabels).indexOf(b.method))
  const total = rows.reduce((sum, row) => sum + Math.max(0, Number(row.amount)), 0)
  const shares = rows.map((row) => Number(row.amount) > 0 ? Number(row.amount) / total * 100 : 0)
  return <article className="card s5">
    <CardHeading icon={CreditCardIcon} title="How customers paid" detail="Orders taken this month" />
    <div className="donut">
      <svg viewBox="0 0 42 42" aria-hidden="true">
        <circle cx="21" cy="21" r="15.9" fill="none" stroke="#F2F5FA" strokeWidth="6" />
        {rows.map((row, i) => {
          const start = shares.slice(0, i).reduce((sum, share) => sum + share, 0)
          const slice = Math.max(0, shares[i] - 1.2)
          return <circle key={row.method} cx="21" cy="21" r="15.9" fill="none" stroke={paymentColors[row.method]}
            strokeWidth="6" pathLength="100" strokeDasharray={slice + " " + (100 - slice)} strokeDashoffset={-start} />
        })}
      </svg>
      <div className="lg flex-1">{rows.map((row) =>
        <div key={row.method}><s style={{ background: paymentColors[row.method] }} /><span>
          {paymentLabels[row.method] ?? row.method}<br /><strong>{formatMoney(row.amount)}</strong>
          {total > 0 && Number(row.amount) >= 0 && " " + Math.round(Number(row.amount) / total * 100) + "%"}
        </span></div>)}</div>
    </div>
  </article>
}

export function Sales({ data: { as_of, charts } }: { data: Dashboard }) {
  const currentMonth = month(new Date(as_of))
  const previousMonth = month(new Date(charts.monthly.at(-2)!.date))
  const bars = charts.monthly.map(({ date, amount }) => ({ label: shortMonth(new Date(date)), amount }))
  bars.push({ label: shortMonth(new Date(as_of)) + " est.", amount: charts.projected })
  const high = Math.max(1, ...bars.map((bar) => Number(bar.amount)))
  const weekdaySales = charts.weekday_averages.map(Number)
  const minDay = Math.min(...weekdaySales)
  const daySpread = Math.max(...weekdaySales) - minDay || 1
  const maxService = Math.max(1, ...charts.services.map((row) => Number(row.amount)))
  return <>
    <article className="card s7">
      <CardHeading icon={BarChart3Icon} color="navy" title="Month by month" detail={currentMonth + " so far, and where it should end"} />
      <div className="cols">{bars.map((bar, i) => <div className="col" key={bar.label} title={bar.label + " · " + formatMoney(bar.amount)}>
        <i className={i === bars.length - 1 ? "proj" : i === bars.length - 2 ? "cur" : undefined}
          style={{ height: Number(bar.amount) / high * 100 + "%" }}><em>{compact(Number(bar.amount))}</em></i>
        <span>{bar.label}</span>
      </div>)}</div>
    </article>
    <Payments payments={charts.payments} />
    <article className="card s7">
      <CardHeading icon={TriangleIcon} title="By service" detail={"This month · line sales vs " + previousMonth} />
      <div className="svc">{charts.services.length === 0 && <p>No service sales this month.</p>}
        {charts.services.map((row) => {
          const change = diff(row.amount, row.previous)
          return <div className="r" key={row.name}>
            <IconTile icon={ShirtIcon} /><div className="nm">{row.name}</div><div className="vv num">{formatMoney(row.amount)}</div>
            <div className="tr"><i style={{ width: Number(row.amount) / maxService * 100 + "%" }} /></div>
            <div className={"dl " + (change !== null && change < 0 ? "dn2" : "up2")}>
              {change === null ? "—" : (change < 0 ? "▼ " : "▲ ") + Math.abs(change) + "%"}
            </div>
          </div>
        })}
      </div>
    </article>
    <article className="card s5">
      <CardHeading icon={CalendarDaysIcon} color="navy" title="Busiest days" detail="Average sales by day · Last 30 days" />
      <div className="heat">{["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map((label, i) => {
        const strength = (weekdaySales[i] - minDay) / daySpread
        return <div key={label} style={{ background: "rgba(46,50,120," + (.08 + strength * .85) + ")", color: strength > .5 ? "#fff" : "var(--navy)" }}
          title={formatMoney(weekdaySales[i])}>{label}<b className="num">{compact(weekdaySales[i])}</b></div>
      })}</div>
      <p className="best-day">Best single day · <b>{Number(charts.best_day.sales) > 0
        ? shortDate(new Date(charts.best_day.date)) + " · " + formatMoney(charts.best_day.sales) : "No sales"}</b></p>
    </article>
  </>
}
