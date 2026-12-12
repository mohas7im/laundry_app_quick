import { AlertTriangleIcon, CheckIcon, CircleXIcon, Clock3Icon, LightbulbIcon, RotateCwIcon, UserRoundPlusIcon, WalletIcon, WashingMachineIcon } from "lucide-react"
import { useId } from "react"
import { Link } from "react-router"
import { formatMoney, shopDateFormat, shopNow } from "@/lib/format"
import type { CustomerRow, Dashboard } from "../dashboard-api"
import { Aging } from "./dashboard-customers"
import { amount, count, initials, month, newComparison } from "../dashboard-format"
import { Avatar, CardHeading, IconTile } from "./dashboard-shared"

const time = shopDateFormat({ hour: "numeric", minute: "2-digit" }).format
const faceColors = ["#48A0D0", "#2E3278", "#6CB6DE", "#5A5FB0"]
const lapsedColors = ["#DD5B45", "#E7836F", "#C9483A"]

function Progress({ data }: { data: Dashboard }) {
  const gradient = useId()
  const date = shopNow(new Date(data.as_of))
  const name = month(new Date(data.as_of))
  const previous = data.charts.monthly.at(-2)!
  const previousMonth = month(new Date(previous.date))
  const total = data.periods.month.sales
  const ratio = Number(previous.amount) > 0 ? Number(total) / Number(previous.amount) : 0
  const days = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 0)).getUTCDate()
  const ahead = Number(total) > Number(data.periods.last_month.sales)
  const pace = ahead ? "▲ Ahead of pace" : Number(total) < Number(data.periods.last_month.sales) ? "▼ Behind pace" : "● On pace"
  return <article className="card s4"><div className="drumcard">
    <div className="drum">
      <svg viewBox="0 0 128 128" aria-hidden="true">
        <defs><linearGradient id={gradient} x2="1" y2="1"><stop stopColor="#48A0D0" /><stop offset="1" stopColor="#2E3278" /></linearGradient></defs>
        <circle cx="64" cy="64" r="56" fill="none" stroke="#E7E8F5" strokeWidth="12" />
        {ratio > 0 && <circle className="ring" cx="64" cy="64" r="56" fill="none" stroke={"url(#" + gradient + ")"}
          strokeWidth="12" strokeLinecap="round" pathLength="100" strokeDasharray="100" strokeDashoffset={100 * (1 - Math.min(ratio, 1))} />}
        <circle cx="64" cy="64" r="40" fill="#EAF4FA" />
      </svg>
      <div className="c"><div><b className="num">{ratio > 0 || Number(previous.amount) ? Math.round(ratio * 100) + "%" : "—"}</b>
        <span>of {previousMonth}</span></div></div>
    </div>
    <div className="drumtx"><h2>{name} so far</h2>
      <p>{formatMoney(total)} of {previousMonth}’s {formatMoney(previous.amount)}, with {days - date.getUTCDate()} days still to go.</p>
      <span className={"ok" + (ahead ? "" : " pace-neutral")}>{pace}</span>
    </div>
  </div></article>
}

function Faces({ rows, total, lapsed = false }: { rows: CustomerRow[]; total: number; lapsed?: boolean }) {
  const colors = lapsed ? lapsedColors : faceColors
  const people = rows.slice(0, colors.length)
  if (!people.length) return null
  return <div className="faces" aria-hidden="true">{people.map((person, i) => <i key={person.id} style={{ background: colors[i] }}>
    {initials(person.name)}
  </i>)}{total > people.length && <i className="faces-more">+{total - people.length}</i>}</div>
}

export function Home({ data }: { data: Dashboard }) {
  const { shop, customers, people, receivables, charts } = data
  const debtor = receivables.top[0]
  const service = charts.services[0]
  const attention = Number(Boolean(debtor)) + Number(shop.stale > 0) + Number(customers.lapsed > 0)
  return <>
    <Progress data={data} />
    <article className="card s7">
      <CardHeading icon={WashingMachineIcon} color="navy" title="In the shop right now" detail={"Updated " + time(new Date(data.as_of))} />
      <div className="tiles">
        <div className="tile"><IconTile icon={RotateCwIcon} /><b>{count(shop.in_production)}</b><span className="tile-label">Being cleaned</span></div>
        <div className="tile"><IconTile icon={CheckIcon} color="grn" /><b>{count(shop.ready)}</b><span className="tile-label">Ready for pickup</span></div>
        <div className="tile w"><IconTile icon={Clock3Icon} color="amb" /><b>{count(shop.stale)}</b><span className="tile-label">Not collected for 7+ days</span></div>
      </div>
    </article>
    <article className="card money s5">
      <CardHeading icon={WalletIcon} color="amb" title="Still to collect" detail={count(receivables.customers) + " customers owe"}
        action={<Link className="go" to="#money">View</Link>} />
      <b className="big num"><small>AED</small>{amount(receivables.amount)}</b>
      <Aging receivables={receivables} />
    </article>
    <div className="duo s7">
      <Link className="card mini" to="#customers"><IconTile icon={UserRoundPlusIcon} />
        <b className="num">{count(customers.new)}</b><div className="l">New customers</div>
        <div className="f">This month · {newComparison(data)}</div><Faces rows={people.new} total={customers.new} />
      </Link>
      <Link className="card mini" to="#customers"><IconTile icon={CircleXIcon} color="cor" />
        <b className="num">{count(customers.lapsed)}</b><div className="l">Not back in 2 months</div>
        <div className="f">They spent {formatMoney(people.lapsed_spend)} before</div><Faces rows={people.lapsed} total={customers.lapsed} lapsed />
      </Link>
    </div>
    <article className="card s5">
      <CardHeading icon={AlertTriangleIcon} color="cor" title="Needs your attention" detail={attention ? count(attention) + (attention === 1 ? " thing today" : " things today") : "Nothing to follow up"} />
      <ul className="list att">
        {debtor && <li><Link to="#money"><Avatar name={debtor.name} company />
          <div className="lm"><div className="n">{debtor.name} owes {formatMoney(debtor.amount)}</div>
            <div className="m"><span className="late">{debtor.days} days</span> · largest outstanding balance</div></div><span className="chev">›</span>
        </Link></li>}
        {shop.stale > 0 && <li><span className="av co i-amb">{count(shop.stale)}</span>
          <div className="lm"><div className="n">{count(shop.stale)} orders waiting a week</div>
            <div className="m">Customers already paid {formatMoney(shop.stale_paid)}</div></div></li>}
        {customers.lapsed > 0 && <li><Link to="#customers"><span className="av co i-sky">{count(customers.lapsed)}</span>
          <div className="lm"><div className="n">{count(customers.lapsed)} customers stopped coming</div>
            <div className="m">Past sales of {formatMoney(people.lapsed_spend)}</div></div><span className="chev">›</span>
        </Link></li>}
      </ul>
    </article>
    <article className="card tipcard s12">
      <CardHeading icon={LightbulbIcon} title="Good to know" detail="From your recent sales" />
      <div className="tips">
        <div><em>1</em><span><strong>Friday and Saturday</strong> brought {charts.weekend_share}% of sales across the last 29 completed days.</span></div>
        {service && <div><em>2</em><span><strong>{service.name}</strong> leads service sales this month at {formatMoney(service.amount)}.</span></div>}
        <div><em>{service ? 3 : 2}</em><span>At this pace {month(new Date(data.as_of))} ends near <strong>{formatMoney(charts.projected)}</strong>.</span></div>
      </div>
    </article>
  </>
}
