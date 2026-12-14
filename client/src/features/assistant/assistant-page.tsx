import { useEffect, useRef, useState, type FormEvent } from "react"
import { ChartNoAxesColumnIncreasing, ChevronRight, ClipboardCheck, Package, Send, Sparkles, UsersRound } from "lucide-react"
import { isAxiosError } from "axios"
import { Link } from "react-router"

import { Button } from "@/components/ui/button"
import { getApiErrorMessage } from "@/lib/api/errors"
import { assistantApi, type Answer, type FactProposal, type Quick } from "./api"
import { FactConfirmation, Facts, Ideas } from "./records"
import { SalesChart, Source } from "./sales-chart"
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

function RobotAvatar() {
  return <img className="assistant-robot-avatar" src="/assistant-robot.svg" width="32" height="32" alt="Assistant" />
}

export function AssistantPage({ panel, open }: { panel: AssistantPanel; open: (panel: AssistantPanel) => void }) {
  const [question, setQuestion] = useState("")
  const [turns, setTurns] = useState<{ question: string; result: Answer }[]>([])
  const [pending, setPending] = useState("")
  const [error, setError] = useState("")
  const [facts, setFacts] = useState<FactProposal[]>([])
  const [proposal, setProposal] = useState("")
  const input = useRef<HTMLInputElement>(null)
  const thread = useRef<HTMLDivElement>(null)
  const inFlight = useRef(false)
  const started = !!(turns.length || pending || error)

  useEffect(() => {
    const list = thread.current
    if (list) list.scrollTop = list.scrollHeight
  }, [turns, pending, error, facts, panel])

  async function send(prompt: string, quick?: Quick) {
    const message = prompt.trim()
    if (!message || inFlight.current) return
    inFlight.current = true
    setQuestion("")
    setError("")
    setPending(message)
    try {
      const history = turns.slice(-6).flatMap((turn) => [
        { role: "user" as const, content: turn.question },
        { role: "assistant" as const, content: turn.result.answer.slice(0, 1500) },
      ])
      const result = await assistantApi.chat(message, history, quick)
      const proposals = result.fact_proposals ?? []
      setFacts((current) => [...current.filter(({ key }) => !proposals.some((fact) => fact.key === key)), ...proposals])
      setTurns((current) => [...current, { question: message, result }])
    } catch (reason) {
      const fallback = "I couldn’t answer that, Boss. Give it another try in a moment."
      const status = isAxiosError(reason) ? reason.response?.status : undefined
      setError(status === 429 || status === 503 ? getApiErrorMessage(reason, fallback) : fallback)
      setQuestion(message)
    } finally {
      inFlight.current = false
      setPending("")
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void send(question)
  }

  return <div className="assistant">
    {panel === "facts" && <Facts />}
    {panel === "ideas" && <Ideas proposed={proposal} />}
    {panel === "chat" && <section className="assistant-chat" aria-label="Chat">
      {started ? <div className="assistant-thread" ref={thread} tabIndex={0} role="log" aria-label="Conversation">
        {turns.map(({ question: prompt, result }, index) => <div className="assistant-turn" key={index}>
          <p className="assistant-user-bubble">{prompt}</p>
          <div className="assistant-answer">
            <RobotAvatar />
            <article className="assistant-bubble">
              <p className="assistant-reply">{result.answer}</p>
              <Source {...result} />
              {result.charts.map((series, chartIndex) => <SalesChart key={chartIndex} chart={series}
                showSource={series.as_of !== result.as_of || series.coverage.join() !== result.coverage.join()} />)}
              <Button variant="outline" size="sm" onClick={() => { setProposal(result.answer.slice(0, 3000)); open("ideas") }}>
                Use in an idea
              </Button>
            </article>
          </div>
        </div>)}
        {facts.map((fact) => <FactConfirmation key={fact.confirmation} fact={fact}
          onDismiss={() => setFacts((current) => current.filter((entry) => entry.confirmation !== fact.confirmation))} />)}
        {pending && <div className="assistant-turn">
          <p className="assistant-user-bubble">{pending}</p>
          <div className="assistant-answer"><RobotAvatar /><p className="assistant-bubble assistant-typing" role="status">Thinking<span>…</span></p></div>
        </div>}
        {error && <p className="assistant-bubble" role="alert">{error}</p>}
      </div> : <Welcome prefill={() => {
        setQuestion("Find an order status for…")
        input.current?.focus()
      }} showSales={() => void send(salesPrompt, "sales_today")} />}
      <form className="assistant-form" onSubmit={submit}>
        <span className="assistant-input-icon"><Sparkles aria-hidden="true" /></span>
        <input id="assistant-question" ref={input} type="text" aria-label="Ask a question"
          placeholder="Ask a question..." value={question} maxLength={1500} readOnly={!!pending}
          onChange={(event) => setQuestion(event.target.value)} />
        <Button className="assistant-send" type="submit" size="icon" aria-label="Send question" disabled={!!pending || !question.trim()}>
          <Send aria-hidden="true" />
        </Button>
      </form>
    </section>}
  </div>
}
