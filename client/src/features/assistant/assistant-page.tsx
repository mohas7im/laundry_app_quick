import { useCallback, useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from "react"
import { ArrowUp, ChevronLeft, SquarePen } from "lucide-react"
import { isAxiosError } from "axios"

import { Button } from "@/components/ui/button"
import { shopDateFormat } from "@/lib/format"
import { getApiErrorMessage } from "@/lib/api/errors"
import { assistantApi, type ChatTurn, type FactProposal, type Quick, type WelcomeData } from "./api"
import { FactConfirmation, Facts, Ideas } from "./records"
import { AnswerCard, UserMessage } from "./answer-card"
import { History } from "./history"
import { MemoryPanel } from "./memory"
import { Robot, RobotAvatar } from "./robot"
import { Welcome } from "./welcome"
import "./assistant.css"

export type AssistantPanel = "chat" | "facts" | "ideas" | "memory"

const shortcuts = [
  { label: "Sales today", question: "How are sales doing today?", quick: "sales_today" },
  { label: "Money due", question: "How much money is due, and what should I chase first?", quick: "money" },
  { label: "Needs attention", question: "What needs my attention today in production, collections and customer activity?", quick: "attention" },
] satisfies { label: string; question: string; quick: Quick }[]

const day = shopDateFormat({ year: "numeric", month: "numeric", day: "numeric" })
const displayDay = shopDateFormat({ day: "numeric", month: "short" })
type Message = { question: string; sent: string }

export function AssistantPage({ panel, open, menu, newChat }: {
  panel: AssistantPanel; open: (panel: AssistantPanel) => void; menu: ReactNode; newChat: () => void
}) {
  const [question, setQuestion] = useState("")
  const [turns, setTurns] = useState<ChatTurn[]>([])
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [pending, setPending] = useState<Message>()
  const [error, setError] = useState("")
  const [facts, setFacts] = useState<FactProposal[]>([])
  const [proposal, setProposal] = useState("")
  const [reading, setReading] = useState(false)
  const [gaze, setGaze] = useState(0)
  const [away, setAway] = useState(false)
  const [quickChoice, setQuickChoice] = useState<Quick>("attention")
  const [data, setData] = useState<WelcomeData>()
  const [welcomeFailed, setWelcomeFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const typingTimer = useRef<number | undefined>(undefined)
  const thread = useRef<HTMLDivElement>(null)
  const request = useRef<AbortController | null>(null)
  const started = Boolean(turns.length || pending || error) && !away
  const last = turns.at(-1)?.result
  const coverage = last?.coverage ?? data?.coverage
  const branch = coverage?.length === 1 ? coverage[0] : "All branches"

  useEffect(() => () => {
    request.current?.abort()
    window.clearTimeout(typingTimer.current)
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    assistantApi.welcome(controller.signal).then(setData).catch(() => {
      if (!controller.signal.aborted) setWelcomeFailed(true)
    })
    return () => controller.abort()
  }, [attempt])

  useLayoutEffect(() => {
    if (started && panel === "chat") window.scrollTo(0, 0)
  }, [started, panel])

  const reopen = useCallback((id: string, savedTurns: ChatTurn[]) => {
    setConversationId(id)
    setTurns(savedTurns)
    setFacts([])
    setQuestion("")
    setError("")
    setAway(false)
  }, [])

  useEffect(() => {
    const list = thread.current
    const latest = Array.from(list?.querySelectorAll(".assistant-turn") ?? []).at(-1)
    if (list && latest) list.scrollTop += latest.getBoundingClientRect().top - list.getBoundingClientRect().top - 2
    if (list && error) list.scrollTop = list.scrollHeight
  }, [turns, pending, error, panel, started])

  async function send(prompt: string, quick?: Quick) {
    const message = prompt.trim()
    if (!message || request.current) return
    const controller = new AbortController()
    request.current = controller
    const userMessage = { question: message, sent: new Date().toISOString() }
    setAway(false)
    setReading(false)
    if (quick) setQuickChoice(quick)
    setQuestion("")
    setError("")
    setPending(userMessage)
    try {
      const result = await assistantApi.chat(message, conversationId, quick, controller.signal)
      if (controller.signal.aborted) return
      setConversationId(result.conversation_id)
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

  const chatActions = <>
    {started || away ? <Button className="assistant-new" type="button" variant="outline" size="icon"
      aria-label="New chat" title="New chat" onClick={newChat}><SquarePen /></Button> : null}
    <History onSelect={reopen} disabled={!!pending} />
    {menu}
  </>

  return <div className="assistant">
    {panel !== "chat" && <header className="assistant-brand">
      <Button type="button" variant="ghost" onClick={() => open("chat")}><ChevronLeft />Back to chat</Button>{menu}
    </header>}
    {panel === "facts" && <Facts />}
    {panel === "ideas" && <Ideas proposed={proposal} />}
    {panel === "memory" && <MemoryPanel />}
    {panel === "chat" && <section className={started ? "assistant-chat assistant-conversation" : "assistant-chat"} aria-label="Chat">
      {started ? <>
        <header className="assistant-chat-header">
          <Button type="button" variant="ghost" size="icon" aria-label="Back" onClick={() => setAway(true)}><ChevronLeft /></Button>
          <RobotAvatar mood={pending ? "thinking" : last?.mood} />
          <div className="assistant-chat-identity">
            <h1 id="owner-title">Comfort Assistant</h1>
            <p><span className="assistant-online" /> <strong>Online</strong> · {branch}</p>
          </div>
          {chatActions}
        </header>
        <div className="assistant-shortcuts" role="group" aria-label="Quick questions">
          {shortcuts.map(({ label, question, quick }) => <Button key={label} variant="outline"
            aria-pressed={quick === quickChoice} disabled={!!pending} onClick={() => void send(question, quick)}>{label}</Button>)}
        </div>
        <div className="assistant-thread" ref={thread} tabIndex={0} role="log" aria-label="Conversation">
          {[...turns, ...(pending ? [{ ...pending, result: undefined }] : [])].map((turn, index, entries) => {
            const sent = new Date(turn.sent)
            const previous = entries[index - 1]
            return <div className="assistant-turn" key={index}>
              {(!previous || day.format(new Date(previous.sent)) !== day.format(sent)) &&
                <time className="assistant-date" dateTime={turn.sent}>{day.format(sent) === day.format(new Date()) ? "Today" : displayDay.format(sent)}</time>}
              <UserMessage {...turn} />
              {turn.result ? <AnswerCard result={turn.result} send={(prompt, quick) => void send(prompt, quick)} busy={!!pending}
                openMemory={() => open("memory")}
                useInIdea={() => { setProposal(turn.result?.answer.slice(0, 3000) ?? ""); open("ideas") }} />
                : <div className="assistant-typing" role="status"><Robot mood="thinking" /><p>Thinking<span>…</span></p></div>}
            </div>
          })}
          {facts.map((fact) => <FactConfirmation key={fact.confirmation} fact={fact}
            onDismiss={() => setFacts((current) => current.filter((entry) => entry.confirmation !== fact.confirmation))} />)}
          {error && <p className="assistant-bubble" role="alert">{error}</p>}
        </div>
      </> : <>
        <header className="assistant-brand"><div><strong>Comfort</strong><span>Assistant</span></div><div className="assistant-brand-actions">{chatActions}</div></header>
        <Welcome reading={reading} gaze={gaze} mood={last?.mood} data={data} failed={welcomeFailed}
          retry={() => { setWelcomeFailed(false); setAttempt((current) => current + 1) }}
          resumed={away ? () => setAway(false) : undefined} send={(prompt) => void send(prompt)} />
      </>}
      <form className="assistant-form" onSubmit={submit}>
        <input id="assistant-question" type="text" aria-label="Message to Comfort Assistant" autoComplete="off"
          placeholder="Talk to me, Boss…" value={question} maxLength={1500} readOnly={!!pending}
          onFocus={() => setReading(true)} onBlur={() => {
            window.clearTimeout(typingTimer.current)
            setReading(false)
          }}
          onChange={(event) => {
            setQuestion(event.target.value)
            setReading(true)
            window.clearTimeout(typingTimer.current)
            typingTimer.current = window.setTimeout(() => setReading(false), 1400)
          }}
          onSelect={(event) => {
            const input = event.currentTarget
            setGaze(input.value.length ? -5 + 10 * (input.selectionStart ?? 0) / input.value.length : 0)
          }} />
        <Button className="assistant-send" type="submit" size="icon" aria-label="Send message" disabled={!!pending || !question.trim()}>
          <ArrowUp aria-hidden="true" />
        </Button>
      </form>
    </section>}
  </div>
}
