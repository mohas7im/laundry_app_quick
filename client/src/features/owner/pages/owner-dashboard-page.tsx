import { useState } from "react"
import { Building2Icon, ChevronRightIcon, Clock3Icon, UserIcon, UserPlusIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Spinner } from "@/components/ui/spinner"
import { formatMoney, shopDateFormat } from "@/lib/format"
import {
  useGetDashboardCustomersQuery, useGetOwnerDashboardQuery, type CustomerGroup, type SalesPeriod,
} from "../dashboard-api"

const dateTime = shopDateFormat({ weekday: "long", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })
const dateOnly = shopDateFormat({ day: "numeric", month: "short", year: "numeric" })
const comparisonTime = shopDateFormat({ weekday: "long", hour: "numeric", minute: "2-digit" })
const count = new Intl.NumberFormat("en-AE")
const percent = new Intl.NumberFormat("en-AE", { style: "percent", maximumFractionDigits: 1 })
const groups = {
  company: { title: "Companies", icon: Building2Icon, description: "Companies ranked by outstanding balance." },
  individual: { title: "Individuals", icon: UserIcon, description: "Individuals ranked by outstanding balance." },
  lapsed: { title: "Lapsed customers", icon: Clock3Icon, description: "Customers whose last order was at least two months ago." },
  new: { title: "New customers", icon: UserPlusIcon, description: "Customers registered this month." },
}
const billCount = (bills: number) => `${count.format(bills)} ${bills === 1 ? "bill" : "bills"}`
const card = "rounded-[22px] border border-[#e3e7f0] bg-white p-4 shadow-sm sm:p-5"

function SalesCard({ title, data, previous }: { title: string; data: SalesPeriod; previous?: SalesPeriod }) {
  const sales = Number(data.sales)
  const paidShare = sales > 0 ? Math.min(100, Math.max(0, Number(data.paid) / sales * 100)) : 0
  const change = previous && Number(previous.sales) > 0 ? sales / Number(previous.sales) - 1 : null

  return (
    <article className="min-w-0 rounded-[20px] border border-white/15 bg-white/7 p-4">
      <h3 className="text-sm font-bold text-[#c2e3f4]">{title}</h3>
      <p className="mt-1 break-words text-[clamp(1.4rem,2.3vw,2.25rem)] font-extrabold tracking-tight tabular-nums">
        {formatMoney(data.sales)}
      </p>
      <p className="mt-1 text-sm text-[#e2e4f3]">{count.format(data.orders)} {data.orders === 1 ? "order" : "orders"}</p>
      {previous && (
        <div className="mt-3 rounded-xl bg-[#48a0d0]/20 px-3 py-2 text-xs leading-relaxed text-[#e2f2fc]">
          {change !== null && <strong>{change > 0 ? "+" : ""}{percent.format(change)} · </strong>}
          Last {comparisonTime.format(new Date(previous.until))} · {formatMoney(previous.sales)} · {count.format(previous.orders)}{" "}
          {previous.orders === 1 ? "order" : "orders"}
        </div>
      )}
      <div className="mt-4 flex h-2 overflow-hidden rounded-full bg-white/15" aria-hidden="true">
        {sales > 0 && (
          <>
            <span className="bg-[#48a0d0]" style={{ width: `${paidShare}%` }} />
            <span className="flex-1 bg-[#e39b2f]" />
          </>
        )}
      </div>
      <dl className="mt-2 space-y-1 text-sm tabular-nums">
        <div className="flex flex-wrap justify-between gap-x-2"><dt>Paid</dt><dd>{formatMoney(data.paid)}</dd></div>
        <div className="flex flex-wrap justify-between gap-x-2"><dt>Pending</dt><dd>{formatMoney(data.pending)}</dd></div>
      </dl>
    </article>
  )
}

function CustomerList({ group }: { group: CustomerGroup }) {
  const [page, setPage] = useState(1)
  const { currentData, isFetching, isError, refetch } = useGetDashboardCustomersQuery({ group, page })

  return (
    <DialogContent className="max-h-[85dvh] grid-rows-[auto_minmax(0,1fr)_auto] overflow-hidden sm:max-w-lg">
      <DialogHeader className="pr-8">
        <DialogTitle>{groups[group].title}</DialogTitle>
        <DialogDescription>{groups[group].description}</DialogDescription>
      </DialogHeader>
      <div className="min-h-0 overflow-y-auto" aria-busy={isFetching}>
        {isFetching ? <p role="status" className="flex gap-2 py-4"><Spinner />Loading customers…</p> : isError ? (
          <div role="alert" className="space-y-2 py-2">
            <p>Couldn’t load customers.</p>
            <Button variant="outline" onClick={() => void refetch()}>Try again</Button>
          </div>
        ) : currentData?.items.length ? (
          <ul className="divide-y divide-[#e3e7f0]">
            {currentData.items.map((row) => (
              <li key={row.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-3">
                <span className="min-w-0 break-words font-semibold">{row.name}</span>
                <span className="tabular-nums text-muted-foreground">
                  {"amount" in row ? `${formatMoney(row.amount)} · ${billCount(row.bills)}` : dateOnly.format(new Date(row.date))}
                </span>
              </li>
            ))}
          </ul>
        ) : <p className="py-4 text-muted-foreground">No customers to show.</p>}
      </div>
      {(page > 1 || (currentData?.total_pages ?? 0) > 1) && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Button variant="outline" className="min-h-10" disabled={page === 1 || isFetching} onClick={() => setPage(page - 1)}>Previous</Button>
          <span>Page {count.format(page)}</span>
          <Button variant="outline" className="min-h-10" disabled={!currentData || page >= currentData.total_pages || isFetching} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      )}
    </DialogContent>
  )
}

function GroupButton({ group, value, detail }: { group: CustomerGroup; value: string; detail?: string }) {
  const { title, icon: Icon } = groups[group]
  const [open, setOpen] = useState(false)

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button variant="ghost" className="h-auto w-full justify-start gap-3 rounded-xl bg-[#f2f5fa] px-3 py-2.5 text-left text-[#1d2046] hover:bg-[#eaf4fa]" />}>
        <Icon className="size-9 shrink-0 rounded-xl bg-[#eaf4fa] p-2 text-[#2e3278]" aria-hidden="true" />
        <span className="min-w-0 flex-1 whitespace-normal">
          <span className="block text-sm font-semibold">{title}</span>
          <strong className="block break-words text-base tabular-nums">{value}</strong>
          {detail && <span className="text-xs text-[#5d6384]">{detail}</span>}
        </span>
        <ChevronRightIcon className="size-4 shrink-0 text-[#5d6384]" aria-hidden="true" />
      </DialogTrigger>
      {open && <CustomerList group={group} />}
    </Dialog>
  )
}

export function OwnerDashboardPage() {
  const { data, isLoading, isError, refetch } = useGetOwnerDashboardQuery(undefined, { refetchOnMountOrArgChange: true })

  return (
    <div className="mx-auto w-full max-w-[1240px] space-y-4 rounded-[24px] bg-[#f2f5fa] p-3 text-[#1d2046] sm:p-5">
      <header className="flex flex-wrap items-center justify-between gap-3 rounded-[18px] bg-white px-4 py-3">
        <img src="/comfort-logo.png" alt="Comfort Plus Laundry" className="h-9 w-auto sm:h-10" />
        <span className="rounded-full bg-[#eaf4fa] px-3 py-1 text-xs font-bold text-[#2e3278]">All branches</span>
      </header>
      <div className="px-1">
        <h1 className="text-2xl font-extrabold tracking-tight sm:text-3xl">Owner dashboard</h1>
        {data && <p className="mt-1 text-sm text-[#5d6384]">As of {dateTime.format(new Date(data.as_of))} Dubai time</p>}
      </div>
      {isLoading && <p role="status" className="flex items-center gap-2 p-4"><Spinner />Loading dashboard…</p>}
      {isError && (
        <div role="alert" className={card}>
          <p>Couldn’t refresh the dashboard.</p>
          <Button className="mt-2 min-h-10" variant="outline" onClick={() => void refetch()}>Try again</Button>
        </div>
      )}
      {data && (
        <>
          <section aria-labelledby="owner-sales" className="relative isolate overflow-hidden rounded-[26px] bg-linear-to-br from-[#2E3278] to-[#1a1d4a] p-4 text-white shadow-lg sm:p-5">
            <div aria-hidden="true" className="pointer-events-none absolute -top-20 -right-14 -z-10 size-60 rounded-full border-[18px] border-[#48A0D0]/30 ring-2 ring-[#a2d0e6]/25 ring-offset-[-40px]" />
            <h2 id="owner-sales" className="mb-3 text-lg font-bold">Sales overview</h2>
            <div className="grid items-start gap-3 lg:grid-cols-3">
              <SalesCard title="Today" data={data.periods.today} previous={data.periods.last_weekday} />
              <SalesCard title="This week" data={data.periods.week} />
              <SalesCard title="This month" data={data.periods.month} />
            </div>
          </section>
          <div className="grid gap-4 md:grid-cols-2">
            <section className={card} aria-labelledby="owner-collections">
              <h2 id="owner-collections" className="mb-3 text-base font-bold">Pending collections</h2>
              <div className="grid gap-2">
                {(["company", "individual"] as const).map((group) => (
                  <GroupButton key={group} group={group} value={formatMoney(data.collections[group].amount)} detail={billCount(data.collections[group].bills)} />
                ))}
              </div>
            </section>
            <section className={card} aria-labelledby="owner-customers">
              <h2 id="owner-customers" className="mb-3 text-base font-bold">Customers</h2>
              <div className="grid gap-2">
                <GroupButton group="lapsed" value={count.format(data.customers.lapsed)} detail="No order in the last 2 months" />
                <GroupButton group="new" value={count.format(data.customers.new)} detail="Registered this month" />
              </div>
            </section>
          </div>
        </>
      )}
    </div>
  )
}
