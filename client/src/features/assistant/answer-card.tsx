import { ChartNoAxesColumnIncreasing, Database, FileText, Lightbulb, Send, Sparkles, UserRound } from "lucide-react"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import { shopDateFormat } from "@/lib/format"
import type { Answer } from "./api"
import { Prose, ResponseBlock, type Action } from "./blocks"
import { SalesChart, Source } from "./sales-chart"

const clock = shopDateFormat({ hour: "numeric", minute: "2-digit" })
const actions = {
  overdue_orders: { label: "Overdue orders", prompt: "List the overdue orders. Which should I handle first?", Icon: FileText },
  unpaid_orders: { label: "Show unpaid orders", prompt: "Show me the unpaid orders. Which should I follow up on first?", Icon: Database },
  sales_report: { label: "View sales report", prompt: "How are sales doing today? Show me an hourly chart.", Icon: ChartNoAxesColumnIncreasing },
  draft_reminder: { label: "Draft follow-up", prompt: "Draft a short, friendly follow-up based on your last recommendation. Ask me who it is for if you need to.", Icon: Send },
} satisfies Record<Action, { label: string; prompt: string; Icon: typeof FileText }>

function Time({ value }: { value: string }) {
  return <time dateTime={value}>{clock.format(new Date(value))}</time>
}

export function UserMessage({ question, sent }: { question: string; sent: string }) {
  return <div className="assistant-user">
    <div><p className="assistant-user-bubble">{question}</p><Time value={sent} /></div>
    <span className="assistant-user-icon"><UserRound aria-hidden="true" /></span>
  </div>
}

export function AnswerCard({ result, send, useInIdea, busy }: {
  result: Answer; send: (prompt: string) => void; useInIdea: () => void; busy: boolean
}) {
  const [expanded, setExpanded] = useState(false)
  const blocks = result.blocks ?? []
  const hasReport = result.checked_data || blocks.some((block) => block.type !== "text") || result.charts.length > 0
  if (!hasReport) return <p className="assistant-reply assistant-plain">
    {result.answer}
  </p>

  const buttons = [...new Set(blocks.flatMap((block) => block.type === "action_buttons" ? block.items : []))]
  const followUps = [...new Set(blocks.flatMap((block) => block.type === "follow_up_questions" ? block.items : []))]
  const period = blocks.find((block) => block.type === "data_source")?.period

  return <article className="assistant-bubble assistant-report">
    <header className="assistant-answer-heading">
      <span className="assistant-mark"><Sparkles aria-hidden="true" /></span>
      <div><h2>Laundry Assistant</h2></div>
      <Time value={result.as_of} />
    </header>
    {blocks.length ? blocks.map((block, index) => <ResponseBlock key={index} block={block} />)
      : <Prose text={result.answer} />}
    {result.charts.map((series, index) => <SalesChart key={index} chart={series}
      showSource={series.as_of !== result.as_of || series.coverage.join() !== result.coverage.join()} />)}
    {result.checked_data !== false && <Source {...result} period={period} />}
    <div className="assistant-controls">
      {buttons.map((action) => {
        const { label, prompt, Icon } = actions[action]
        return <Button key={action} variant="outline" size="sm" disabled={busy} onClick={() => send(prompt)}>
          <Icon aria-hidden="true" />{label}
        </Button>
      })}
      {blocks.length > 0 && <Button variant="outline" size="sm" aria-expanded={expanded}
        onClick={() => setExpanded((value) => !value)}>{expanded ? "Show less" : "Show more"}</Button>}
      <Button variant="outline" size="sm" onClick={useInIdea}><Lightbulb aria-hidden="true" />Use in an idea</Button>
    </div>
    {expanded && <Prose text={result.answer} />}
    {followUps.length > 0 && <div className="assistant-controls assistant-followups" aria-label="Follow-up questions">
      {followUps.map((prompt) => <Button key={prompt} variant="ghost" size="sm" disabled={busy} onClick={() => send(prompt)}>
        {prompt}
      </Button>)}
    </div>}
  </article>
}
