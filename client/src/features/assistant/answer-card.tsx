import { Check, ChevronRight, Copy, Lightbulb, SquarePen } from "lucide-react"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import { shopDateFormat } from "@/lib/format"
import type { Answer, Quick } from "./api"
import { Prose, ResponseBlock, type Action } from "./blocks"
import { RobotAvatar } from "./robot"
import { SalesChart, Source } from "./sales-chart"

const clock = shopDateFormat({ hour: "2-digit", minute: "2-digit", hour12: false })
const actions: Record<Action, { label: string; prompt: string; Icon: typeof Copy; quick?: Quick }> = {
  overdue_orders: { label: "See late orders", prompt: "List the overdue orders. Which should I handle first?", Icon: ChevronRight, quick: "overdue" },
  unpaid_orders: { label: "See unpaid orders", prompt: "Which customers have open balances, and who should I follow up on first?", Icon: ChevronRight, quick: "unpaid" },
  sales_report: { label: "View sales report", prompt: "How are sales doing today? Show me an hourly chart.", Icon: ChevronRight, quick: "sales_today" },
  draft_reminder: { label: "Draft reminder", prompt: "Draft a short, friendly reminder based on your last recommendation. Ask me who it is for if you need to.", Icon: SquarePen },
}

export function UserMessage({ question, sent }: { question: string; sent: string }) {
  return <div className="assistant-user">
    <p className="assistant-user-bubble">{question}</p>
    <time dateTime={sent}>{clock.format(new Date(sent))}</time>
  </div>
}

export function AnswerCard({ result, send, useInIdea, openMemory, busy }: {
  result: Answer; send: (prompt: string, quick?: Quick) => void; useInIdea: () => void; openMemory: () => void; busy: boolean
}) {
  const [expanded, setExpanded] = useState(false)
  const [copyStatus, setCopyStatus] = useState("")
  const blocks = result.blocks ?? []
  const hasReport = Boolean(result.checked_data || result.charts.length || blocks.length)
  const isRequest = result.answer.includes("New in the app:")
  const buttons = [...new Set(blocks.flatMap((block) => block.type === "action_buttons" ? block.items : []))]
  const followUps = [...new Set(blocks.flatMap((block) => block.type === "follow_up_questions" ? block.items : []))]
  const period = blocks.find((block) => block.type === "data_source")?.period

  async function copy() {
    try {
      await navigator.clipboard.writeText(result.answer)
      setCopyStatus("Copied")
    } catch {
      setCopyStatus("Couldn’t copy")
    }
  }

  return <>
    <RobotAvatar mood={result.mood} size={44} />
    <article className="assistant-bubble assistant-report">
      {blocks.length ? blocks.map((block, index) => <ResponseBlock key={index} block={block} />) : <Prose text={result.answer} />}
      {result.charts.map((series, index) => <SalesChart key={index} chart={series} dataSource={result.data_source}
        showSource={series.as_of !== result.as_of || series.coverage.join() !== result.coverage.join()} />)}
      {(hasReport || isRequest || result.memory_pending) && <div className="assistant-controls assistant-answer-actions">
        {buttons.map((action, index) => {
          const { label, prompt, Icon, quick } = actions[action]
          return <Button key={action} className={index ? "assistant-secondary" : "assistant-primary"}
            variant={index ? "outline" : "default"} disabled={busy}
            onClick={() => send(prompt, quick)}>
            {action === "draft_reminder" && <Icon aria-hidden="true" />}{label}
            {action !== "draft_reminder" && <Icon aria-hidden="true" />}
          </Button>
        })}
        {blocks.length > 0 && <Button variant="ghost" aria-expanded={expanded}
          onClick={() => setExpanded((value) => !value)}>{expanded ? "Hide full answer" : "Full answer"}</Button>}
        {(hasReport || isRequest) && <Button variant="ghost" onClick={useInIdea}><Lightbulb aria-hidden="true" />Use in an idea</Button>}
        {result.memory_pending && <Button variant="outline" onClick={openMemory}>Review what I learned</Button>}
      </div>}
      {expanded && <Prose text={result.answer} />}
      <footer className="assistant-answer-footer">
        {hasReport && <Source {...result} period={period} />}
        {copyStatus && <span role="status">{copyStatus}</span>}
        <Button type="button" variant="outline" size="icon" aria-label="Copy answer" onClick={() => void copy()}>
          {copyStatus === "Copied" ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
        </Button>
      </footer>
    </article>
    {followUps.length > 0 && <div className="assistant-quick-replies">
      <h2>Quick replies</h2>
      <div className="assistant-controls" aria-label="Follow-up questions">
        {followUps.map((prompt) => <Button key={prompt} variant="ghost" disabled={busy} onClick={() => send(prompt)}>
          {prompt}
        </Button>)}
      </div>
    </div>}
  </>
}
