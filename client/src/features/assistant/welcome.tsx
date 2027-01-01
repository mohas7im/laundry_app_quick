import { useEffect, useState } from "react"
import { Clock3, CreditCard, Lightbulb, TrendingDown } from "lucide-react"

import { shopDateFormat } from "@/lib/format"
import type { WelcomeData } from "./api"
import { WhatsNew } from "./whats-new"
import { Robot, type RobotMood } from "./robot"

const tiles = { money: CreditCard, orders: Clock3, sales: TrendingDown, customers: Lightbulb }
const date = shopDateFormat({ weekday: "short", day: "numeric", month: "short" })
const hour = shopDateFormat({ hour: "numeric", hourCycle: "h23" })
const day = shopDateFormat({ year: "numeric", month: "2-digit", day: "2-digit" })

function TypedLine({ text }: { text: string }) {
  const [length, setLength] = useState(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches ? text.length : 0)
  useEffect(() => {
    const timer = window.setInterval(() => setLength((current) => {
      if (current + 3 >= text.length) window.clearInterval(timer)
      return current + 3
    }), 23)
    return () => window.clearInterval(timer)
  }, [text])
  return <span className="assistant-typed-line">
    <span className="sr-only">{text}</span>
    <span aria-hidden="true" className="assistant-typed-full">{text}</span>
    <span aria-hidden="true" className="assistant-typed-visible">{text.slice(0, length)}</span>
  </span>
}

export function Welcome({ reading, gaze, mood, send, data, retry, failed, resumed }: {
  reading: boolean; gaze: number; mood?: RobotMood; send: (prompt: string) => void; data?: WelcomeData
  retry: () => void; failed: boolean; resumed?: () => void
}) {
  const [opened] = useState(() => {
    const now = new Date()
    let first = true
    try {
      first = localStorage.getItem("comfort-assistant-opened") !== day.format(now)
    } catch { /* Storage may be unavailable in private browsing. */ }
    return { now, first }
  })
  useEffect(() => {
    try { localStorage.setItem("comfort-assistant-opened", day.format(opened.now)) } catch { /* Storage is optional. */ }
  }, [opened.now])
  const now = data ? new Date(data.as_of) : opened.now
  const h = Number(hour.format(now))
  const dateParts = date.formatToParts(now)
  const today = ["weekday", "day", "month"].map((part) => dateParts.find(({ type }) => type === part)?.value).join(" ")
  const greeting = data?.greeting ?? (h < 12 ? "Good morning, Boss." : h < 17 ? "Good afternoon, Boss." : "Good evening, Boss.")
  const friendly = opened.first ? "Ready to take a look at the shop?" : "What’s on your mind?"
  const smallTalk = opened.first && data ? data.small_talk : friendly
  return <div className="assistant-welcome">
    <div className="assistant-hero">
      <div className="assistant-greeting">
        <strong>{greeting.replace(/\.$/, "")} 👋</strong>
        {reading ? <span>I am listening. Take your time.</span> : <TypedLine key={smallTalk} text={smallTalk} />}
      </div>
      <Robot mood={reading ? "reading" : mood ?? (h < 5 ? "sleepy" : "idle")} gaze={gaze} />
      <h1 id="owner-title">What shall we look at, Boss?</h1>
      <p>Sales, money, customers or a fresh idea. Ask me like you would ask a friend.</p>
    </div>
    {data?.news?.length ? <WhatsNew news={data.news} /> : null}
    <div className="assistant-picks">
      <div className="assistant-picks-heading"><h2>Picked for you today</h2><time dateTime={now.toISOString()}>{today}</time></div>
      {data ? <div className="assistant-actions" role="group" aria-label="Suggested questions">
        {data.suggestions.map(({ topic, title, detail, prompt }) => {
          const Icon = tiles[topic]
          return <button className="assistant-action" data-topic={topic} key={topic} type="button" onClick={() => send(prompt)}>
            <span className="assistant-action-heading"><span className="assistant-tile"><Icon aria-hidden="true" /></span><small>{detail}</small></span>
            <span>{title}</span>
          </button>
        })}
      </div> : failed ? <p role="status">Couldn’t load suggestions.{" "}
        <button className="underline" type="button" onClick={retry}>Try again</button>
      </p> : <p role="status">Loading suggestions…</p>}
      {resumed && <button className="assistant-resume" type="button" onClick={resumed}>Resume chat</button>}
    </div>
  </div>
}
