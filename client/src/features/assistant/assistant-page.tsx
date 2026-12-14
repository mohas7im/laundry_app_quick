import { useEffect, useRef, useState, type FormEvent } from "react"
import { ChartNoAxesColumnIncreasing, ChevronRight, ClipboardCheck, Database, Package, Send, Sparkles, TriangleAlert, Truck, UsersRound } from "lucide-react"
import { isAxiosError } from "axios"
import { Link } from "react-router"

import { Button } from "@/components/ui/button"
import { getApiErrorMessage } from "@/lib/api/errors"
import { assistantApi, type Answer, type FactProposal, type Quick } from "./api"
import { FactConfirmation, Facts, Ideas } from "./records"
import { AnswerCard, UserMessage } from "./answer-card"
import "./assistant.css"

export type AssistantPanel = "chat" | "facts" | "ideas"

const salesPrompt = "How are sales doing today? Show me an hourly chart."

function Welcome({ prefill, showSales }: { prefill: () => void; showSales: () => void }) {
  const actions = [
    { title: "Create a new order", detail: "Start a laundry or dry-cleaning order", Icon: ClipboardCheck, tone: "purple", to: "/orders/new" },
    { title: "Check order status", detail: "Find an update on an order", Icon: Package, tone: "blue", run: prefill },
    { title: "Add a new customer", detail: "Create a customer profile", Icon: UsersRound, tone: "green", to: "/customers?new=1" },
    { title: "View sales report", detail: "See today’s sales and performance", Icon: ChartNoAxesColumnIncreasing, tone: "orange", run: showSales },
  ]
  return <div className="assistant-welcome">
    <img className="assistant-mascot" src="/assistant-robot.svg" alt="" width="410" height="280" />
    <h2>How can I help you today?</h2>
    <p>Ask me anything about Comfort Laundry — orders, customers, payments, reports, or how to do a task.</p>
    <div className="assistant-actions">
      {actions.map(({ title, detail, Icon, tone, to, run }) => {
        const contents = <>
          <span className={`assistant-tile ${tone}`}><Icon aria-hidden="true" /></span>
          <span><strong>{title}</strong><small>{detail}</small></span>
          <ChevronRight className="assistant-chevron" aria-hidden="true" />
        </>
        return to
          ? <Link className="assistant-action" key={title} to={to}>{contents}</Link>
          : <button className="assistant-action" key={title} type="button" onClick={run}>{contents}</button>
      })}
    </div>
  </div>
}

const shortcuts = [
  { label: "Sales summary", Icon: ChartNoAxesColumnIncreasing, question: "How are sales doing this week?", quick: "sales" },
  { label: "Money due", Icon: Database, question: "How much money is due, and what should I chase first?", quick: "money" },
  { label: "What needs attention", Icon: TriangleAlert, question: "What needs attention in production, collections and customer activity?", quick: "attention" },
  { label: "Today’s pickups", Icon: Truck, question: "What’s ready for customers to pick up today? Do we know which pickups are scheduled?" },
] satisfies { label: string; Icon: typeof Truck; question: string; quick?: Quick }[]

type Message = { question: string; sent: string }

export function AssistantPage({ panel, open }: { panel: AssistantPanel; open: (panel: AssistantPanel) => void }) {
  const [question, setQuestion] = useState("")
  const [turns, setTurns] = useState<(Message & { result: Answer })[]>([])
  const [pending, setPending] = useState<Message>()
  const [error, setError] = useState("")
  const [facts, setFacts] = useState<FactProposal[]>([])
  const [proposal, setProposal] = useState("")
  const input = useRef<HTMLInputElement>(null)
  const thread = useRef<HTMLDivElement>(null)
  const request = useRef<AbortController | null>(null)
  const started = !!(turns.length || pending || error)

  useEffect(() => () => request.current?.abort(), [])

  useEffect(() => {
    const list = thread.current
    const latest = Array.from(list?.querySelectorAll(".assistant-turn") ?? []).at(-1)
    if (list && latest) list.scrollTop += latest.getBoundingClientRect().top - list.getBoundingClientRect().top - 2
    if (list && error) list.scrollTop = list.scrollHeight
  }, [turns, pending, error, panel])

  async function send(prompt: string, quick?: Quick) {
    const message = prompt.trim()
    if (!message || request.current) return
    const controller = new AbortController()
    request.current = controller
    const userMessage = { question: message, sent: new Date().toISOString() }
    setQuestion("")
    setError("")
    setPending(userMessage)
    try {
      const history = turns.slice(-6).flatMap((turn) => [
        { role: "user" as const, content: turn.question },
        { role: "assistant" as const, content: turn.result.answer.slice(0, 1500) },
      ])
      const result = await assistantApi.chat(message, history, quick, controller.signal)
      if (controller.signal.aborted) return
      const proposals = result.fact_proposals ?? []
      setFacts((current) => [...current.filter(({ key }) => !proposals.some((fact) => fact.key === key)), ...proposals])
      setTurns((current) => [...current, { ...userMessage, result }])
    } catch (reason) {
      if (controller.signal.aborted) return
      const fallback = "I couldn’t answer that, Boss. Give it another try in a moment."
      const status = isAxiosError(reason) ? reason.response?.status : undefined
      setError(status === 429 || status === 503 ? getApiErrorMessage(reason, fallback) : fallback)
      setQuestion(message)
    } finally {
      request.current = null
      if (!controller.signal.aborted) setPending(undefined)
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void send(question)
  }

  return <div className="assistant">
    {panel === "facts" && <Facts />}
    {panel === "ideas" && <Ideas proposed={proposal} />}
    {panel === "chat" && <section className={started ? "assistant-chat assistant-conversation" : "assistant-chat"} aria-label="Chat">
      {started ? <>
        <div className="assistant-shortcuts" role="group" aria-label="Quick questions">
          {shortcuts.map(({ label, Icon, question, quick }) => <Button key={label} variant="outline" size="sm"
            disabled={!!pending} onClick={() => void send(question, quick)}><Icon aria-hidden="true" />{label}</Button>)}
        </div>
        <div className="assistant-thread" ref={thread} tabIndex={0} role="log" aria-label="Conversation">
          {turns.map((turn, index) => <div className="assistant-turn" key={index}>
            <UserMessage {...turn} />
            <AnswerCard result={turn.result} send={(prompt) => void send(prompt)} busy={!!pending}
              useInIdea={() => { setProposal(turn.result.answer.slice(0, 3000)); open("ideas") }} />
          </div>)}
          {facts.map((fact) => <FactConfirmation key={fact.confirmation} fact={fact}
            onDismiss={() => setFacts((current) => current.filter((entry) => entry.confirmation !== fact.confirmation))} />)}
          {pending && <div className="assistant-turn">
            <UserMessage {...pending} />
            <p className="assistant-plain assistant-typing" role="status">Thinking<span>…</span></p>
          </div>}
          {error && <p className="assistant-bubble" role="alert">{error}</p>}
        </div>
      </> : <Welcome prefill={() => {
        setQuestion("What's the status of order ")
        input.current?.focus()
      }} showSales={() => void send(salesPrompt, "sales_today")} />}
      <form className="assistant-form" onSubmit={submit}>
        <span className="assistant-input-icon"><Sparkles aria-hidden="true" /></span>
        <input id="assistant-question" ref={input} type="text" aria-label="Ask a question"
          placeholder={started ? "Ask a follow-up…" : "Ask a question…"} value={question} maxLength={1500} readOnly={!!pending}
          onChange={(event) => setQuestion(event.target.value)} />
        <Button className="assistant-send" type="submit" size="icon" aria-label="Send question" disabled={!!pending || !question.trim()}>
          <Send aria-hidden="true" />
        </Button>
      </form>
    </section>}
  </div>
}
