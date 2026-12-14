import { useEffect, useState } from "react"
import { Link, useLocation } from "react-router"

import { Button } from "@/components/ui/button"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Spinner } from "@/components/ui/spinner"
import { AssistantPage, type AssistantPanel } from "@/features/assistant/assistant-page"
import { useAssistantViewport } from "@/features/assistant/use-assistant-viewport"
import { useAuth } from "@/lib/auth/use-auth"
import { shopDateFormat } from "@/lib/format"
import { Customers, Money } from "../components/dashboard-customers"
import { Home } from "../components/dashboard-home"
import { Sales, SalesHero } from "../components/dashboard-sales"
import { initials } from "../dashboard-format"
import { useGetOwnerDashboardQuery, type Period } from "../dashboard-api"
import { rememberOwnerWorkspace } from "../workspace"
import "../owner-dashboard.css"

const tabs = {
  home: { label: "Home", path: "M3 11l9-8 9 8M5 10v10h14V10M10 20v-6h4v6" },
  sales: { label: "Sales", path: "M3 17l6-6 4 4 8-8M15 7h6v6" },
  customers: { label: "Customers", path: "M13 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM2 21v-1a6 6 0 0 1 6-6h2a6 6 0 0 1 6 6v1M17 4a4 4 0 0 1 0 8M22 21v-1a6 6 0 0 0-4-5.6" },
  money: { label: "Money", path: "M16 12.5h2M6 6V5a2 2 0 0 1 2-2h8" },
  assistant: { label: "Assistant", path: "M8 10h8M8 14h4M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2h-9l-5 3v-3a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z" },
}
type Tab = keyof typeof tabs
const dateFormat = shopDateFormat({ weekday: "long", day: "numeric", month: "long" })
const hourFormat = shopDateFormat({ hour: "numeric", hourCycle: "h23" })

function TabLinks({ tab }: { tab: Tab }) {
  return Object.entries(tabs).map(([key, { label, path }]) => (
    <Link key={key} to={"#" + key} aria-current={key === tab ? "page" : undefined}>
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
        strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {key === "money" && <rect x="2" y="6" width="20" height="13" rx="3" />}
        <path d={path} />
      </svg><span>{label}</span>
    </Link>
  ))
}

function OwnerMenu({ assistant, newChat }: {
  assistant?: (panel: AssistantPanel) => void
  newChat: () => void
}) {
  const { user, logout } = useAuth()
  return (
    <DropdownMenu>
      <DropdownMenuTrigger className="account" aria-label={assistant ? "Assistant and owner menu" : "Owner menu"}>
        <span className="me">{initials(user?.full_name || user?.email || "Owner")}</span>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="min-w-44">
        {assistant && <>
          <DropdownMenuItem onClick={newChat}>New chat</DropdownMenuItem>
          <DropdownMenuItem onClick={() => assistant("chat")}>Chat</DropdownMenuItem>
          <DropdownMenuItem onClick={() => assistant("facts")}>Facts</DropdownMenuItem>
          <DropdownMenuItem onClick={() => assistant("ideas")}>Ideas</DropdownMenuItem>
          <DropdownMenuItem onClick={() => assistant("memory")}>What I’ve learned about you</DropdownMenuItem>
          <DropdownMenuItem render={<Link to="/shop" onClick={() => rememberOwnerWorkspace("full")} />}>Full software</DropdownMenuItem>
        </>}
        <DropdownMenuItem render={<Link to="/owner/users" />}>Users &amp; passwords</DropdownMenuItem>
        <DropdownMenuItem render={<Link to="/owner/access" />}>Owner access</DropdownMenuItem>
        <DropdownMenuItem onClick={() => void logout()}>Sign out</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

export function BossAppPage() {
  const { hash } = useLocation()
  const key = hash.slice(1)
  const tab: Tab = Object.hasOwn(tabs, key) ? key as Tab : "home"
  const { data, isLoading, isError, refetch } = useGetOwnerDashboardQuery(undefined, { refetchOnMountOrArgChange: true, skip: tab === "assistant" })
  const inAssistant = tab === "assistant"
  const shell = useAssistantViewport(inAssistant)
  const [panel, setPanel] = useState<AssistantPanel>("chat")
  const [chatKey, setChatKey] = useState(0)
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
    assistant: ["Assistant"],
    money: ["Money owed", "Payments customers still have to make"],
  }

  function newChat() {
    setChatKey((current) => current + 1)
    setPanel("chat")
  }

  return <div ref={shell} className={inAssistant ? "owner-dashboard assistant-active" : "owner-dashboard"}>
    {!inAssistant && <header className="bar"><div className="barin">
      <img src="/owner-comfort-logo.png" alt="Comfort+ Your Neighbourhood Laundry" />
      <Link className="full-software" to="/shop" onClick={() => rememberOwnerWorkspace("full")}>
        Full software
      </Link>
      <OwnerMenu newChat={newChat} />
    </div></header>}
    <main className="wrap">
      <section className="view on" key={tab} aria-labelledby={inAssistant && panel !== "chat" ? undefined : "owner-title"}>
        {!inAssistant && <div className="greet"><h1 id="owner-title">{headings[tab][0]}</h1>{headings[tab][1] && <p>{headings[tab][1]}</p>}</div>}
        {inAssistant && <AssistantPage key={chatKey} panel={panel} open={setPanel} newChat={newChat}
          menu={<OwnerMenu assistant={setPanel} newChat={newChat} />} />}
        {tab !== "assistant" && isLoading && <p role="status" className="flex gap-2"><Spinner />Loading dashboard…</p>}
        {tab !== "assistant" && isError && <div className="card" role="alert">Couldn’t refresh the dashboard.{" "}
          <Button variant="outline" onClick={() => void refetch()}>Try again</Button>
        </div>}
        {data && tab === "home" && <>
          <SalesHero data={data} period={homePeriod} select={setHomePeriod} span="s8" showPeriodTotals /><Home data={data} />
        </>}
        {data && tab === "sales" && <>
          <SalesHero data={data} period={salesPeriod} select={setSalesPeriod} span="s12" /><Sales data={data} />
        </>}
        {data && tab === "customers" && <Customers data={data} />}
        {data && tab === "money" && <Money data={data} />}
      </section>
    </main>
    <nav className="tabs" aria-label="Main menu"><TabLinks tab={tab} /></nav>
  </div>
}
