import { ChartNoAxesColumnIncreasing, CircleAlert, Database, Package, Target, UsersRound } from "lucide-react"
import Markdown from "react-markdown"
import remarkGfm from "remark-gfm"

import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { ResponseChart } from "./response-chart"

type Tone = "info" | "warning" | "success"
export type Action = "overdue_orders" | "unpaid_orders" | "sales_report" | "draft_reminder"
const topicIcons = {
  production: Package, collections: Database, customers: UsersRound, sales: ChartNoAxesColumnIncreasing, general: CircleAlert,
}
export type ChartBlock = {
  type: "chart"; kind: "bar" | "line" | "donut"; title: string; unit: "AED" | "count" | "%"
  points: { label: string; value: string }[]
}
export type Block =
  | { type: "text" | "markdown" | "recommendation"; text: string }
  | { type: "heading"; title: string }
  | { type: "section"; topic: keyof typeof topicIcons; title: string; subtitle?: string; facts: string[] }
  | { type: "kpi_grid"; items: { label: string; value: string; detail?: string }[] }
  | { type: "table"; title: string; columns: string[]; rows: string[][] }
  | ChartBlock
  | { type: "alert"; tone: Tone | "summary"; text: string }
  | { type: "status"; title: string; tone: Tone }
  | { type: "progress"; title: string; value: number }
  | { type: "steps"; title: string; items: string[] }
  | { type: "action_buttons"; items: Action[] }
  | { type: "follow_up_questions"; items: string[] }
  | { type: "data_source"; period: string }

function safeLink(url: string) {
  if (["\\", "\t", "\r", "\n"].some((character) => url.includes(character))) return undefined
  if (/^https?:\/\//i.test(url) || /^\/(?!\/)/.test(url) || url.startsWith("#")) return url
  return undefined
}

export function Prose({ text }: { text: string }) {
  return <div className="assistant-prose"><Markdown skipHtml disallowedElements={["img"]}
    remarkPlugins={[remarkGfm]} urlTransform={safeLink} components={{
      a: ({ href, children }) => href
        ? <a href={href} target={/^https?:/i.test(href) ? "_blank" : undefined} rel="noreferrer">{children}</a>
        : <span>{children}</span>,
      table: ({ children }) => <div className="assistant-table-scroll" tabIndex={0} role="region" aria-label="Response table"><table>{children}</table></div>,
    }}>{text}</Markdown></div>
}

export function ResponseBlock({ block }: { block: Block }) {
  switch (block.type) {
    case "text":
      return <p className="assistant-reply">{block.text}</p>
    case "markdown":
      return <Prose text={block.text} />
    case "heading":
      return <h3>{block.title}</h3>
    case "alert":
      return <div className={"assistant-callout " + block.tone}>
        <ChartNoAxesColumnIncreasing aria-hidden="true" /><Prose text={block.text} />
      </div>
    case "recommendation":
      return <div className="assistant-callout recommendation">
        <Target aria-hidden="true" /><div><h3>Recommended next action</h3><Prose text={block.text} /></div>
      </div>
    case "section": {
      const Icon = topicIcons[block.topic]
      return <section className="assistant-detail">
        <div className="assistant-detail-heading"><span className={"assistant-tile " + block.topic}><Icon aria-hidden="true" /></span>
          <div><h3>{block.title}</h3>{block.subtitle && <p>{block.subtitle}</p>}</div>
        </div>
        <ul>{block.facts.map((fact, index) => <li key={index}><Prose text={fact} /></li>)}</ul>
      </section>
    }
    case "kpi_grid":
      return <dl className="assistant-kpis">{block.items.map((item, index) => <div key={index}>
        <dt>{item.label}</dt><dd>{item.value}{item.detail && <small>{item.detail}</small>}</dd>
      </div>)}</dl>
    case "table":
      return <div className="assistant-table-scroll" role="region" aria-label={block.title} tabIndex={0}><Table>
        <caption>{block.title}</caption>
        <TableHeader><TableRow>{block.columns.map((column, index) => <TableHead key={index} scope="col">{column}</TableHead>)}</TableRow></TableHeader>
        <TableBody>{block.rows.map((row, index) => <TableRow key={index}>
          {row.map((cell, cellIndex) => <TableCell key={cellIndex}>{cell}</TableCell>)}
        </TableRow>)}</TableBody>
      </Table></div>
    case "chart":
      return <ResponseChart block={block} />
    case "status":
      return <p className={"assistant-status " + block.tone}><CircleAlert aria-hidden="true" />{block.title}</p>
    case "progress":
      return <label className="assistant-progress">{block.title} <strong>{block.value}%</strong>
        <progress value={block.value} max={100} />
      </label>
    case "steps":
      return <section className="assistant-steps"><h3>{block.title}</h3>
        <ol>{block.items.map((item, index) => <li key={index}><Prose text={item} /></li>)}</ol>
      </section>
    default:
      return null
  }
}
