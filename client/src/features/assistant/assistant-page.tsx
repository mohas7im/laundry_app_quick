import { useCallback, useRef, useState, type FormEvent } from "react"
import { Mic, Square } from "lucide-react"
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts"

import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { getApiErrorMessage } from "@/lib/api/errors"
import { formatMoney, shopDateFormat } from "@/lib/format"
import { assistantApi, type Answer, type Chart, type Coverage, type FactProposal, type Quick } from "./api"
import { FactConfirmation, Facts, Ideas } from "./records"
import { useVoice } from "./use-voice"
import "./assistant.css"

const shortcuts: { label: string; key: Quick; prompt: string }[] = [
  { label: "Sales", key: "sales", prompt: "Show recent sales for the last 7 days as a trend and summarize sales this week." },
  { label: "Money Due", key: "money", prompt: "How much is owed, and how much falls into each age bucket?" },
  { label: "What Needs Attention", key: "attention", prompt: "What needs attention in production, collections and customer activity?" },
]
const statusLabels = {
  idle: "I'm here, Boss. What's on your mind?", connecting: "Connecting…", listening: "Listening…",
  thinking: "Thinking…", speaking: "Speaking…",
}
const stamp = shopDateFormat({ day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })
const day = shopDateFormat({ day: "numeric", month: "short" })
const hour = shopDateFormat({ hour: "numeric", minute: "2-digit" })

function Source({ coverage, as_of, coverage_note }: Coverage) {
  return (
    <p className="assistant-source">
      {coverage_note && `${coverage_note} · `}{coverage.join(", ") || "No branches recorded"} · As of {stamp.format(new Date(as_of))}
    </p>
  )
}

function SalesChart({ chart }: { chart: Chart }) {
  const [kind, setKind] = useState<"line" | "bar">("line")
  const Plot = kind === "line" ? LineChart : BarChart
  const data = chart.data.points.map((point) => ({
    date: (chart.data.granularity === "hour" ? hour : day).format(new Date(point.date)), sales: Number(point.sales),
  }))
  return <figure className="assistant-chart">
    <figcaption>Sales trend · AED</figcaption>
    <div className="assistant-controls">
      <Button size="sm" variant={kind === "line" ? "default" : "outline"} onClick={() => setKind("line")}>Line</Button>
      <Button size="sm" variant={kind === "bar" ? "default" : "outline"} onClick={() => setKind("bar")}>Bar</Button>
    </div>
    <ResponsiveContainer width="100%" height={225}>
      <Plot data={data}>
        <CartesianGrid vertical={false} stroke="#e3e7f0" />
        <XAxis dataKey="date" minTickGap={30} tick={{ fontSize: 11 }} />
        <YAxis width={55} tick={{ fontSize: 11 }} />
        <Tooltip formatter={(value) => formatMoney(Number(value))} />
        {kind === "line" ? <Line dataKey="sales" name="Sales" type="monotone" stroke="#373d8d" strokeWidth={3} dot={data.length < 9} />
          : <Bar dataKey="sales" name="Sales" fill="#373d8d" radius={[5, 5, 0, 0]} />}
      </Plot>
    </ResponsiveContainer>
    <Source {...chart} />
  </figure>
}

export function AssistantPage() {
  const [panel, setPanel] = useState<"talk" | "facts" | "ideas">("talk")
  const [question, setQuestion] = useState("")
  const [turns, setTurns] = useState<{ question: string; result: Answer }[]>([])
  const [pending, setPending] = useState("")
  const [error, setError] = useState("")
  const [chart, setChart] = useState<Chart>()
  const [details, setDetails] = useState<Answer>()
  const [facts, setFacts] = useState<FactProposal[]>([])
  const [proposal, setProposal] = useState("")
  const audio = useRef<HTMLAudioElement>(null)
  const setAudioStream = useCallback((stream: MediaStream | null) => {
    if (audio.current) audio.current.srcObject = stream
  }, [])
  const playAudio = useCallback(async () => { await audio.current?.play() }, [])
  const voice = useVoice(setAudioStream, playAudio, setChart, addFact, setDetails)

  function addFact(fact: FactProposal) {
    setFacts((current) => [...current.filter(({ key }) => key !== fact.key), fact])
  }

  async function send(prompt: string, quick?: Quick) {
    if (!prompt.trim() || pending) return
    setError("")
    setPending(prompt)
    try {
      const history = turns.slice(-6).flatMap((turn) => [
        { role: "user" as const, content: turn.question },
        { role: "assistant" as const, content: turn.result.answer.slice(0, 1500) },
      ])
      const result = await assistantApi.chat(prompt.trim(), history, quick)
      result.fact_proposals?.forEach(addFact)
      setTurns((current) => [...current, { question: prompt.trim(), result }])
      setQuestion("")
    } catch (reason) {
      setError(getApiErrorMessage(reason, "The assistant is temporarily unavailable. Please try again."))
    } finally {
      setPending("")
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void send(question)
  }

  function open(next: typeof panel) {
    if (next !== "talk") voice.stop()
    setPanel(next)
  }

  return <div className="assistant">
    <nav className="assistant-controls assistant-nav" aria-label="Assistant screens">
      <Button variant={panel === "talk" ? "default" : "outline"} onClick={() => open("talk")}>Talk & chat</Button>
      <Button variant={panel === "facts" ? "default" : "outline"} onClick={() => open("facts")}>Facts</Button>
      <Button variant={panel === "ideas" ? "default" : "outline"} onClick={() => { setProposal(""); open("ideas") }}>Ideas</Button>
    </nav>
    {panel === "facts" && <Facts />}
    {panel === "ideas" && <Ideas proposed={proposal} />}
    {panel === "talk" && <>
      <section className="card assistant-voice" aria-label="Voice">
        <audio ref={audio} autoPlay aria-hidden="true" />
        {voice.state === "idle"
          ? <Button className="assistant-talk" onClick={() => void voice.start()}><Mic /> Talk</Button>
          : <Button className="assistant-talk" variant="outline" onClick={voice.stop}><Square /> Stop</Button>}
        <p role="status">{statusLabels[voice.state]}</p>
        {voice.needsAudio && <Button variant="outline" onClick={() => void voice.enableAudio()}>Enable audio</Button>}
        {voice.error && <p role="alert">{voice.error}</p>}
        {voice.coverage && <Source {...voice.coverage} />}
      </section>
      {facts.map((fact) => <FactConfirmation key={fact.confirmation} fact={fact}
        onDismiss={() => setFacts((current) => current.filter((entry) => entry.confirmation !== fact.confirmation))} />)}
      {details && <section className="card assistant-voice" aria-label="Details from Talk">
        <p className="assistant-reply">{details.answer}</p><Source {...details} />
        {details.charts.map((series, index) => <SalesChart key={index} chart={series} />)}
      </section>}
      {chart && <section className="card"><SalesChart chart={chart} /></section>}
      <section className="card assistant-chat" aria-label="Chat">
        <div className="assistant-controls">
          {shortcuts.map(({ label, key, prompt }) => <Button key={key} variant="outline"
            disabled={!!pending} onClick={() => void send(prompt, key)}>{label}</Button>)}
          {turns.length === 0 && <Button variant="outline" disabled={!!pending}
            onClick={() => void send("What would help you get to know my laundry business?")}>Get to know my laundry</Button>}
        </div>
        {turns.length > 0 && <div className="assistant-turns">
          {turns.map(({ question: prompt, result }, index) => <article className="assistant-turn" key={index}>
            <h3>{prompt}</h3><p className="assistant-reply">{result.answer}</p><Source {...result} />
            {result.charts.map((series, chartIndex) => <SalesChart key={chartIndex} chart={series} />)}
            <Button variant="outline" size="sm" onClick={() => { setProposal(result.answer.slice(0, 3000)); open("ideas") }}>
              Use in an idea
            </Button>
          </article>)}
        </div>}
        {pending && <p role="status">Thinking about your question…</p>}
        {error && <p role="alert">{error}</p>}
        <form className="assistant-form" onSubmit={submit}>
          <label htmlFor="assistant-question">What are we working on, Boss?</label>
          <Textarea id="assistant-question" placeholder="What should I focus on this week?"
            value={question} maxLength={1500} onChange={(event) => setQuestion(event.target.value)} />
          <Button type="submit" disabled={!!pending || !question.trim()}>Send</Button>
        </form>
      </section>
    </>}
  </div>
}
