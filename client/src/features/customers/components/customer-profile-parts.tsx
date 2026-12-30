import { useState } from "react"
import { Link } from "react-router"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { lineText } from "@/features/orders/lib/summary"
import { STATUS_LABELS, type OrderSearchRow } from "@/features/orders/types"
import { formatMoney, shopDateFormat } from "@/lib/format"
import type { Customer, CustomerPayment, CustomerSummary } from "../types"

const date = shopDateFormat({ day: "numeric", month: "short", year: "numeric" })
const dateTime = shopDateFormat({ day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" })
const day = (at: string | null) => (at ? date.format(new Date(at)) : "—")
const days = (n: number) => `${n} ${n === 1 ? "day" : "days"}`
/** Long lists open in steps: a hotel can have hundreds of orders. */
const STEP = 20

function lastSeen(n: number | null) {
  if (n === null) return undefined
  return n <= 0 ? "Today" : n === 1 ? "Yesterday" : `${n} days ago`
}

function Figure({ label, value, detail, tone }: { label: string; value: string; detail?: string; tone?: "due" | "ok" }) {
  const colour = tone === "due" ? "text-destructive" : tone === "ok" ? "text-emerald-700 dark:text-emerald-400" : ""
  return (
    <div className="rounded-lg border p-3">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className={`text-base font-semibold tabular-nums sm:text-lg ${colour}`}>{value}</dd>
      {detail && <dd className="text-xs text-muted-foreground">{detail}</dd>}
    </div>
  )
}

export function ProfileFigures({ summary: s }: { summary: CustomerSummary }) {
  const owes = Number(s.balance) > 0
  const here = [s.in_workshop && `${s.in_workshop} in the workshop`, s.ready && `${s.ready} ready`].filter(Boolean)
  return (
    <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4">
      <Figure
        label="Still to pay"
        value={formatMoney(s.balance)}
        detail={s.unpaid_orders ? `${s.unpaid_orders} ${s.unpaid_orders === 1 ? "order" : "orders"}` : undefined}
        tone={owes ? "due" : "ok"}
      />
      <Figure label="Orders so far" value={String(s.orders)} detail={here.join(" · ") || undefined} />
      <Figure label="Total ordered" value={formatMoney(s.total_ordered)} detail={`Average ${formatMoney(s.average_order)}`} />
      <Figure label="Total paid" value={formatMoney(s.total_paid)} />
      <Figure label="Last order" value={day(s.last_order_at)} detail={lastSeen(s.days_since_last_order)} />
      <Figure label="First order" value={day(s.first_order_at)} />
      <Figure
        label="Comes about every"
        value={s.days_between_orders === null ? "—" : s.days_between_orders < 1 ? "Same day" : days(s.days_between_orders)}
      />
      <Figure label="Cancelled orders" value={String(s.cancelled_orders)} />
    </dl>
  )
}

function OrderLink({ id, number, newTab }: { id: string; number: string; newTab?: boolean }) {
  return (
    <Link
      to={`/orders/${id}`}
      target={newTab ? "_blank" : undefined}
      className="py-1 font-medium text-primary tabular-nums underline-offset-4 hover:underline"
    >
      {number}
    </Link>
  )
}

function Stepped<T extends { id: string }>({ rows, empty, children }: {
  rows: T[]
  empty: string
  children: (row: T) => React.ReactNode
}) {
  const [shown, setShown] = useState(STEP)
  if (!rows.length) return <p className="rounded-lg border p-6 text-center text-muted-foreground">{empty}</p>
  return (
    <div className="grid gap-2">
      <ul className="divide-y rounded-lg border">
        {rows.slice(0, shown).map((row) => (
          <li key={row.id} className="flex items-start justify-between gap-3 p-3">
            {children(row)}
          </li>
        ))}
      </ul>
      {rows.length > shown && (
        <Button variant="outline" size="lg" className="h-10" onClick={() => setShown(shown + STEP)}>
          Show more ({rows.length - shown} left)
        </Button>
      )}
    </div>
  )
}

export function ProfileOrders({ orders, empty, newTab }: { orders: OrderSearchRow[]; empty: string; newTab?: boolean }) {
  return (
    <Stepped rows={orders} empty={empty}>
      {(o) => (
        <>
          <div className="grid min-w-0 gap-0.5">
            <span className="flex flex-wrap items-center gap-2">
              <OrderLink id={o.id} number={o.number} newTab={newTab} />
              <Badge variant="outline">
                {o.status === "received" && o.stage_name ? o.stage_name : STATUS_LABELS[o.status]}
              </Badge>
              {o.rack && o.status === "ready" && <Badge variant="secondary">Rack {o.rack}</Badge>}
              {o.is_express && <Badge>Express</Badge>}
            </span>
            <span className="text-xs text-muted-foreground">{dateTime.format(new Date(o.created_at))}</span>
            <span className="text-xs">{o.summary.map(lineText).join(", ") || "Bag drop"}</span>
          </div>
          <div className="shrink-0 text-right tabular-nums">
            <div className="font-medium">{formatMoney(o.total)}</div>
            {o.status !== "cancelled" &&
              (Number(o.balance) > 0 ? (
                <div className="text-xs font-medium text-destructive">Due {formatMoney(o.balance)}</div>
              ) : (
                <div className="text-xs text-muted-foreground">Paid</div>
              ))}
          </div>
        </>
      )}
    </Stepped>
  )
}

export function ProfilePayments({ payments, newTab }: { payments: CustomerPayment[]; newTab?: boolean }) {
  return (
    <Stepped rows={payments} empty="No payments at this branch yet.">
      {(p) => (
        <>
          <div className="grid gap-0.5">
            <span className="flex flex-wrap items-center gap-2">
              Order <OrderLink id={p.order} number={p.order_number} newTab={newTab} />
              <Badge variant="outline">{p.method_name}</Badge>
              {p.kind === "refund" && <Badge variant="destructive">Refund</Badge>}
            </span>
            <span className="text-xs text-muted-foreground">
              {dateTime.format(new Date(p.created_at))} · {p.received_by_name}
            </span>
            {p.reason && <span className="text-xs">{p.reason}</span>}
          </div>
          <span className="shrink-0 font-medium tabular-nums">
            {p.kind === "refund" && "− "}
            {formatMoney(p.amount)}
          </span>
        </>
      )}
    </Stepped>
  )
}

export function ProfileDetails({ customer: c, summary }: { customer: Customer; summary: CustomerSummary }) {
  const rows: [string, string][] = [
    ["Usually brings", summary.popular_items.map((i) => `${i.item_name} (${i.orders})`).join(", ")],
    ["Notes", c.notes],
    ["Preferences", c.preferences_text],
    ["Address", c.address],
    ["Email", c.email],
    ["Price list", c.price_list_name],
    ["Discount", Number(c.discount_percent) > 0 ? `${Number(c.discount_percent)}% on every order` : ""],
    ["Registered", `${day(c.created_at)}, ${c.branch_name}`],
  ]
  return (
    <dl className="divide-y rounded-lg border">
      {rows.map(([label, value]) => (
        <div key={label} className="grid gap-0.5 p-3 sm:grid-cols-[10rem_1fr]">
          <dt className="text-muted-foreground">{label}</dt>
          <dd className="break-words whitespace-pre-line">{value || "—"}</dd>
        </div>
      ))}
    </dl>
  )
}
