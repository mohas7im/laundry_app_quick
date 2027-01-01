import { ENDPOINTS } from "@/lib/api/endpoints"
import { apiClient } from "@/lib/api/client"
import { http, type Page } from "@/lib/api/http"
import type { Block } from "./blocks"

const path = ENDPOINTS.owner.assistant
export type Coverage = { coverage: string[]; as_of: string; coverage_note?: string }
export type Point = { date: string; sales: string }
export type Chart = Coverage & { data: { period: string; granularity: string; points: Point[] } }
export type FactProposal = { key: string; label: string; value: string; confirmation: string }
export type Mood = "happy" | "concerned" | "neutral"
export type Answer = Coverage & {
  answer: string; charts: Chart[]; fact_proposals: FactProposal[]; blocks?: Block[]; checked_data?: boolean
  mood?: Mood; data_source?: "live" | "test"; memory_pending?: boolean
}
export type ChatTurn = { question: string; sent: string; result: Answer }
export type Conversation = { id: string; title: string; updated_at: string }
export type Memory = { id: number; kind: string; text: string; source_message_date: string; active: boolean }
export type Suggestion = {
  topic: "money" | "orders" | "sales" | "customers"
  title: string
  detail: string
  prompt: string
}
/** A new thing in the app and where to find it (api/assistant/whats_new.py). */
export type News = { id: string; date: string; title: string; text: string; link: string; link_label: string }
export type WelcomeData = Coverage & { greeting: string; small_talk: string; suggestions: Suggestion[]; news?: News[]; talk?: boolean }
export type Quick = "sales" | "sales_today" | "money" | "attention" | "overdue" | "unpaid"
export type FactInput = { key: string; value: string; source: string; effective_date: string }
export type Fact = FactInput & { id: number; history: (FactInput & { recorded_until: string })[] }
export type IdeaInput = { title: string; problem: string; proposal: string; acceptance_criteria: string }
export type Idea = IdeaInput & { id: number; status: "draft" | "shared"; shared_at: string | null }
/** What the stream sends while the answer is being written (api/assistant/views.py, ChatStreamView). */
type StreamEvent = { text?: string; reset?: boolean; result?: Answer & { conversation_id: string }; error?: string }
export class AssistantError extends Error {}

const DEEP = /\b(strategy|deep analysis|business plan|growth plan|expansion plan|strategic plan)\b/i

async function stream(
  body: Record<string, unknown>, signal: AbortSignal, onText: (text: string) => void,
): Promise<Answer & { conversation_id: string }> {
  // The fetch adapter keeps the sign-in refresh of apiClient and lets us read the answer while it arrives.
  const { data } = await apiClient.post<ReadableStream<Uint8Array>>(path + "chat/stream/", body, {
    adapter: "fetch", responseType: "stream", signal, timeout: 75_000, headers: { Accept: "text/event-stream, application/json" },
  })
  const reader = data.pipeThrough(new TextDecoderStream() as ReadableWritablePair<string, Uint8Array>).getReader()
  let rest = "", text = ""
  for (;;) {
    const { value, done } = await reader.read()
    if (done) throw new AssistantError("The line dropped, Boss. Please ask me again.")
    const lines = (rest + value).split("\n")
    rest = lines.pop() ?? ""
    for (const line of lines) {
      if (!line.startsWith("data:")) continue
      const event = JSON.parse(line.slice(5)) as StreamEvent
      if (event.error) throw new AssistantError(event.error)
      if (event.result) return event.result
      text = event.reset ? "" : text + (event.text ?? "")
      onText(text)
    }
  }
}

export const assistantApi = {
  welcome: (signal: AbortSignal) => http.get<WelcomeData>(path + "welcome/", { signal }),
  conversations: (page: number, signal: AbortSignal) =>
    http.get<Page<Conversation>>(path + "conversations/", { params: { page_number: page, page_size: 20 }, signal }),
  conversation: (id: string, signal: AbortSignal) =>
    http.get<{ id: string; turns: ChatTurn[] }>(path + "conversations/" + id + "/", { signal }),
  chat: (question: string, conversation_id: string | null, options: { quick?: Quick; talk?: boolean }, signal: AbortSignal,
    onText: (text: string) => void) =>
    stream({ question, conversation_id, quick: options.quick, talk: options.talk, structured: true, plan_b: true,
      deep: !options.talk && DEEP.test(question) }, signal, onText),
  /** The words in a WAV recording. */
  hear: (recording: Blob, language: "en" | "ml", signal: AbortSignal) =>
    http.post<{ text: string }>(path + "talk/hear/" + (language === "ml" ? "?lang=ml" : ""), recording, { headers: { "Content-Type": "audio/wav" }, signal, timeout: 25_000 }),
  /** Speech for a sentence, as MP3. */
  say: (text: string, signal: AbortSignal) =>
    apiClient.post<ArrayBuffer>(path + "talk/say/", { text }, { responseType: "arraybuffer", signal, timeout: 25_000 }).then(({ data }) => data),
  memories: (page: number, signal: AbortSignal) =>
    http.get<Page<Memory>>(path + "memory/", { params: { page_number: page, page_size: 20 }, signal }),
  saveMemory: (id: number, value: Partial<Pick<Memory, "text" | "active">>) =>
    http.patch<Memory>(path + "memory/" + id + "/", value),
  deleteMemory: (id: number) => http.delete(path + "memory/" + id + "/"),
  facts: (page: number) => http.get<Page<Fact>>(path + "facts/", { params: { page_number: page, page_size: 20 } }),
  confirmFact: (confirmation: string) => http.post<Fact>(path + "facts/confirm/", { confirmation }),
  saveFact: (value: FactInput, id?: number) => id
    ? http.patch<Fact>(path + "facts/" + id + "/", value)
    : http.post<Fact>(path + "facts/", value),
  ideas: (page: number) => http.get<Page<Idea>>(path + "ideas/", { params: { page_number: page, page_size: 20 } }),
  saveIdea: (value: IdeaInput) => http.post<Idea>(path + "ideas/", value),
  share: (id: number) => http.post<Idea>(path + "ideas/" + id + "/share/"),
}
