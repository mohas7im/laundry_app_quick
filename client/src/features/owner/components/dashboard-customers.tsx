import { useState } from "react"
import { BellIcon, Clock3Icon, ListFilterIcon, MessageCircleIcon, PhoneIcon, StarIcon, TrophyIcon, UserRoundPlusIcon, UsersRoundIcon } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Spinner } from "@/components/ui/spinner"
import { formatMoney } from "@/lib/format"
import { useGetDashboardCustomersQuery, type CustomerGroup, type CustomerRow, type Dashboard } from "../dashboard-api"
import { amount, count, day, month, newComparison } from "../dashboard-format"
import { Avatar, CardHeading, DrumDecoration, IconTile } from "./dashboard-shared"

const plural = (n: number, unit: string) => count(n) + " " + unit + (n === 1 ? "" : "s")

function Contact({ row, reminder = false }: { row: CustomerRow; reminder?: boolean }) {
  const phone = row.phone
  if (!/^\+[1-9]\d{6,14}$/.test(phone)) return null
  const text = reminder ? "?text=" + encodeURIComponent("Hello " + row.name +
    ", a reminder from Comfort Plus Laundry that you have " + formatMoney(row.amount) + " outstanding. Thank you.") : ""
  return <div className="acts">
    {!reminder && <a className="ib" href={"tel:" + phone} aria-label={"Call " + row.name}><PhoneIcon size={18} /></a>}
    <a className={reminder ? "ib" : "ib wa"} href={"https://wa.me/" + phone.slice(1) + text}
      target="_blank" rel="noopener noreferrer" aria-label={(reminder ? "Remind " : "WhatsApp ") + row.name}>
      {reminder ? <BellIcon size={18} /> : <MessageCircleIcon size={18} />}
    </a>
  </div>
}

function Rows({ group, rows }: { group: CustomerGroup | "top"; rows: CustomerRow[] }) {
  if (!rows.length) return <p className="empty">No customers to show.</p>
  const debtor = group === "debtors" || group === "company" || group === "individual"
  return <ul className="list">{rows.map((row, i) => <li key={row.id}>
    <Avatar name={row.name} company={row.customer_type === "company"} />
    <div className="lm">
      <div className="n" title={row.name}>{row.name}</div>
      <div className="m">
        {group === "lapsed" && "Last came " + day(new Date(row.date)) + " · spent " + formatMoney(row.amount)}
        {group === "new" && "Joined " + day(new Date(row.date))}
        {group === "top" && plural(row.orders, "order") + (i === 0 ? " · #1 this month" : "")}
        {debtor && <><span className={row.days > 30 ? "late" : undefined}>{plural(row.days, "day")}</span>
          {" · " + (row.customer_type === "company" ? "Company" : "Person") + " · " + plural(row.bills, "bill")}</>}
      </div>
    </div>
    {group !== "lapsed" && <div className="le"><b className="num">{formatMoney(row.amount)}</b>
      {group === "new" && <div className="m">spent</div>}
    </div>}
    {group === "lapsed" && <Contact row={row} />}
    {debtor && <Contact row={row} reminder />}
  </li>)}</ul>
}

function Drilldown({ group, title }: { group: CustomerGroup; title: string }) {
  const [page, setPage] = useState(1)
  const { currentData, isFetching, isError, refetch } = useGetDashboardCustomersQuery({ group, page })
  return <DialogContent className="owner-dashboard-dialog max-h-[85dvh] grid-rows-[auto_minmax(0,1fr)_auto] overflow-hidden sm:max-w-lg">
    <DialogHeader className="pr-8"><DialogTitle>{title}</DialogTitle><DialogDescription>Customer list</DialogDescription></DialogHeader>
    <div className="min-h-0 overflow-y-auto" aria-busy={isFetching}>
      {isFetching ? <p role="status" className="flex gap-2"><Spinner />Loading customers…</p> : isError
        ? <div role="alert">Couldn’t load customers. <Button variant="outline" onClick={() => void refetch()}>Try again</Button></div>
        : <Rows group={group} rows={currentData?.items ?? []} />}
    </div>
    {(page > 1 || (currentData?.total_pages ?? 0) > 1) && <div className="flex items-center justify-between gap-2">
      <Button variant="outline" disabled={page === 1 || isFetching} onClick={() => setPage(page - 1)}>Previous</Button>
      <span>Page {page}</span>
      <Button variant="outline" disabled={!currentData || page >= currentData.total_pages || isFetching}
        onClick={() => setPage(page + 1)}>Next</Button>
    </div>}
  </DialogContent>
}

function SeeAll({ group, title, total }: { group: CustomerGroup; title: string; total: number }) {
  const [open, setOpen] = useState(false)
  return <Dialog open={open} onOpenChange={setOpen}>
    <DialogTrigger render={<button className="more" type="button" />}>See all {count(total)}</DialogTrigger>
    {open && <Drilldown group={group} title={title} />}
  </Dialog>
}

export function Customers({ data }: { data: Dashboard }) {
  const served = data.periods.month.customers
  return <>
    <div className="duo s12">
      <article className="card mini"><IconTile icon={UsersRoundIcon} color="navy" />
        <b className="num">{count(served)}</b><div className="l">Served this month</div>
        <div className="f">{served ? Math.round(100 * data.people.returning / served) : 0}% are regulars</div>
      </article>
      <article className="card mini"><IconTile icon={UserRoundPlusIcon} />
        <b className="num sky-text">{count(data.customers.new)}</b><div className="l">New this month</div>
        <div className="f">{newComparison(data)}</div>
      </article>
    </div>
    <article className="card s6">
      <CardHeading icon={Clock3Icon} color="cor" title="Not back in 2 months"
        detail={count(data.customers.lapsed) + " people · biggest spenders first"} />
      <Rows group="lapsed" rows={data.people.lapsed} />
      {data.customers.lapsed > data.people.lapsed.length && <SeeAll group="lapsed" title="Not back in 2 months" total={data.customers.lapsed} />}
    </article>
    <article className="card s6">
      <CardHeading icon={StarIcon} title="New this month" detail={"Registered in " + month(new Date(data.as_of))} />
      <Rows group="new" rows={data.people.new} />
      {data.customers.new > data.people.new.length && <SeeAll group="new" title="New this month" total={data.customers.new} />}
    </article>
    <article className="card s6">
      <CardHeading icon={TrophyIcon} color="navy" title="Top customers" detail="This month" />
      <Rows group="top" rows={data.people.top} />
    </article>
  </>
}

const ageColors = ["var(--sky)", "var(--amber)", "var(--coral)"]

export function Aging({ receivables, hero = false }: { receivables: Dashboard["receivables"]; hero?: boolean }) {
  const labels = [hero ? "This week (0–7 days)" : "0–7 days", "8–30 days", "Over 30 days"]
  return <>
    <div className="stack" aria-hidden="true">{receivables.aging.map((value, i) => Number(value) > 0 &&
      <i key={labels[i]} style={{ flex: Number(value), background: ageColors[i] }} />)}</div>
    <div className="lg">{receivables.aging.map((value, i) => <div key={labels[i]}>
      <s style={{ background: ageColors[i] }} />{labels[i]}<b className="num">{formatMoney(value)}</b>
    </div>)}</div>
  </>
}

function CollectionGroup({ group, collection }: { group: "company" | "individual"; collection: Dashboard["collections"]["company"] }) {
  const [open, setOpen] = useState(false)
  const title = group === "company" ? "Companies" : "Individuals"
  return <Dialog open={open} onOpenChange={setOpen}>
    <DialogTrigger render={<button type="button" className="collection-group" />}>
      <b className="num">{amount(collection.amount)}</b><span>{title} · {plural(collection.bills, "bill")}</span>
    </DialogTrigger>
    {open && <Drilldown group={group} title={title} />}
  </Dialog>
}

export function Money({ data }: { data: Dashboard }) {
  const { receivables, collections } = data
  return <>
    <article className="hero s5 owed-hero">
      <DrumDecoration />
      <div className="hl">Still to collect · {plural(receivables.customers, "customer")}</div>
      <div className="amt num"><small>AED</small>{amount(receivables.amount)}</div>
      <Aging receivables={receivables} hero />
      <div className="trio">
        <CollectionGroup group="company" collection={collections.company} />
        <CollectionGroup group="individual" collection={collections.individual} />
        <div><b className="num">{count(receivables.bills)}</b><span>Unpaid bills</span></div>
      </div>
    </article>
    <article className="card s7">
      <CardHeading icon={ListFilterIcon} color="amb" title="Who owes the most" detail="Tap the bell to open a WhatsApp reminder" />
      <Rows group="debtors" rows={receivables.top} />
      {receivables.customers > receivables.top.length && <SeeAll group="debtors" title="Who owes the most" total={receivables.customers} />}
    </article>
  </>
}
