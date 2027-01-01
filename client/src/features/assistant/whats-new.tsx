import { useState } from "react"
import { Sparkles } from "lucide-react"
import { Link } from "react-router"

import { rememberOwnerWorkspace } from "@/features/owner/workspace"
import type { News } from "./api"

const storageKey = "comfort-assistant-news-seen"

function seenNews(): string[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(storageKey) ?? "[]")
    return Array.isArray(saved) ? saved.filter((id) => typeof id === "string") : []
  } catch {
    return [] // Storage may be unavailable in private browsing.
  }
}

/** New things in the app and where to find them, until Boss taps "Got it". */
export function WhatsNew({ news }: { news: News[] }) {
  const [seen, setSeen] = useState(seenNews)
  const fresh = news.filter((item) => !seen.includes(item.id))
  if (!fresh.length) return null

  function dismiss(id: string) {
    const next = [...seen, id]
    setSeen(next)
    try { localStorage.setItem(storageKey, JSON.stringify(next)) } catch { /* Hidden for this visit only. */ }
  }

  return <section className="assistant-news" aria-label="What’s new">
    {fresh.map((item) => <article key={item.id}>
      <small><Sparkles aria-hidden="true" />What’s new</small>
      <h2>{item.title}</h2>
      <p>{item.text}</p>
      <div>
        {item.link.endsWith(".html") ? <a href={item.link}>{item.link_label}</a>
          : <Link to={item.link} onClick={() => { if (!item.link.startsWith("/owner")) rememberOwnerWorkspace("full") }}>{item.link_label}</Link>}
        <button type="button" onClick={() => dismiss(item.id)}>Got it</button>
      </div>
    </article>)}
  </section>
}
