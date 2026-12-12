import { useEffect, useState } from "react"
import { Link, useLocation } from "react-router"

import { Button } from "@/components/ui/button"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Spinner } from "@/components/ui/spinner"
import { useAuth } from "@/lib/auth/use-auth"
import { shopDateFormat } from "@/lib/format"
import { Customers, Money } from "../components/dashboard-customers"
import { Home } from "../components/dashboard-home"
import { Sales, SalesHero } from "../components/dashboard-sales"
import { initials } from "../dashboard-format"
import { useGetOwnerDashboardQuery, type Period } from "../dashboard-api"
import "../owner-dashboard.css"

const tabs = {
  home: { label: "Home", path: "M3 11l9-8 9 8M5 10v10h14V10M10 20v-6h4v6" },
  sales: { label: "Sales", path: "M3 17l6-6 4 4 8-8M15 7h6v6" },
  customers: { label: "Customers", path: "M13 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM2 21v-1a6 6 0 0 1 6-6h2a6 6 0 0 1 6 6v1M17 4a4 4 0 0 1 0 8M22 21v-1a6 6 0 0 0-4-5.6" },
  money: { label: "Money", path: "M16 12.5h2M6 6V5a2 2 0 0 1 2-2h8" },
}
type Tab = keyof typeof tabs
const dateFormat = shopDateFormat({ weekday: "long", day: "numeric", month: "long" })
const hourFormat = shopDateFormat({ hour: "numeric", hourCycle: "h23" })

function TabLinks({ tab, desktop = false }: { tab: Tab; desktop?: boolean }) {
  return Object.entries(tabs).map(([key, { label, path }]) => (
    <Link key={key} to={"#" + key} aria-current={key === tab ? "page" : undefined}>
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
        strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {key === "money" && <rect x="2" y="6" width="20" height="13" rx="3" />}
        <path d={path} />
      </svg><span>{desktop && key === "money" ? "Money owed" : label}</span>
    </Link>
  ))
}

function OwnerMenu({ desktop = false }: { desktop?: boolean }) {
  const { user, logout } = useAuth()
  return (
    <DropdownMenu>
      <DropdownMenuTrigger className="account" aria-label="Owner menu">
        <span className="me">{initials(user?.full_name || user?.email || "Owner")}</span>
        {desktop && <span>{user?.full_name || "Owner"}</span>}
      </DropdownMenuTrigger>
      <DropdownMenuContent align={desktop ? "start" : "end"} side={desktop ? "top" : "bottom"} className="min-w-44">
        <DropdownMenuItem render={<Link to="/shop" />}>Shop view</DropdownMenuItem>
        <DropdownMenuItem render={<Link to="/owner/users" />}>Users &amp; passwords</DropdownMenuItem>
        <DropdownMenuItem render={<Link to="/owner/access" />}>Owner access</DropdownMenuItem>
        <DropdownMenuItem onClick={() => void logout()}>Sign out</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

export function OwnerDashboardPage() {
  const { hash } = useLocation()
  const key = hash.slice(1)
  const tab: Tab = Object.hasOwn(tabs, key) ? key as Tab : "home"
  const { data, isLoading, isError, refetch } = useGetOwnerDashboardQuery(undefined, { refetchOnMountOrArgChange: true })
  const [homePeriod, setHomePeriod] = useState<Period>("month")
  const [salesPeriod, setSalesPeriod] = useState<Period>("month")
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [tab])

  const [openedAt] = useState(() => new Date())
  const now = data ? new Date(data.as_of) : openedAt
  const hour = Number(hourFormat.format(now))
  const greeting = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening"
  const headings = {
    home: [greeting + " 👋", dateFormat.format(now) + " · All branches"],
    sales: ["Sales", "How the shop is doing"],
    customers: ["Customers", "New faces, regulars, and who to bring back"],
    money: ["Money owed", "Payments customers still have to make"],
  }

  return <div className="owner-dashboard">
    <div className="shell">
      <aside className="side">
        <div className="lgo"><img src="/owner-comfort-logo.png" alt="Comfort+ Your Neighbourhood Laundry" /></div>
        <nav aria-label="Main menu"><TabLinks tab={tab} desktop /></nav>
        <div className="br"><OwnerMenu desktop /></div>
      </aside>
      <div>
        <header className="bar"><div className="barin">
          <img src="/owner-comfort-logo.png" alt="Comfort+ Your Neighbourhood Laundry" />
          <OwnerMenu />
        </div></header>
        <main className="wrap">
          <section className="view on" key={tab} aria-labelledby="owner-title">
            <div className="greet"><h1 id="owner-title">{headings[tab][0]}</h1><p>{headings[tab][1]}</p></div>
            {isLoading && <p role="status" className="flex gap-2"><Spinner />Loading dashboard…</p>}
            {isError && <div className="card" role="alert">Couldn’t refresh the dashboard.{" "}
              <Button variant="outline" onClick={() => void refetch()}>Try again</Button>
            </div>}
            {data && tab === "home" && <>
              <SalesHero data={data} period={homePeriod} select={setHomePeriod} span="s8" /><Home data={data} />
            </>}
            {data && tab === "sales" && <>
              <SalesHero data={data} period={salesPeriod} select={setSalesPeriod} span="s12" /><Sales data={data} />
            </>}
            {data && tab === "customers" && <Customers data={data} />}
            {data && tab === "money" && <Money data={data} />}
          </section>
        </main>
      </div>
    </div>
    <nav className="tabs" aria-label="Main menu"><TabLinks tab={tab} /></nav>
  </div>
}
