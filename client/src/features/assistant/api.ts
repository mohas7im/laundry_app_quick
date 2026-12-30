import { ENDPOINTS } from "@/lib/api/endpoints"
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
export type WelcomeData = Coverage & { greeting: string; small_talk: string; suggestions: Suggestion[]; news?: News[] }
export type Quick = "sales" | "sales_today" | "money" | "attention" | "overdue" | "unpaid"
export type FactInput = { key: string; value: string; source: string; effective_date: string }
export type Fact = FactInput & { id: number; history: (FactInput & { recorded_until: string })[] }
export type IdeaInput = { title: string; problem: string; proposal: string; acceptance_criteria: string }
export type Idea = IdeaInput & { id: number; status: "draft" | "shared"; shared_at: string | null }
export type Voice = Coverage & { sdp: string; lease: string; duration_seconds: number }

export function isChart(value: unknown): value is Chart {
  if (!value || typeof value !== "object" || !("data" in value)) return false
  const data = value.data
  return !!data && typeof data === "object" && "points" in data && Array.isArray(data.points)
}

export type VoiceUsage = {
  input_tokens: number
  output_tokens: number
  input_token_details?: {
    audio_tokens?: number
    cached_tokens_details?: { text_tokens?: number; audio_tokens?: number }
  }
  output_token_details?: { audio_tokens?: number }
}

export const assistantApi = {
  welcome: (signal: AbortSignal) => http.get<WelcomeData>(path + "welcome/", { signal }),
  conversations: (page: number, signal: AbortSignal) =>
    http.get<Page<Conversation>>(path + "conversations/", { params: { page_number: page, page_size: 20 }, signal }),
  conversation: (id: string, signal: AbortSignal) =>
    http.get<{ id: string; turns: ChatTurn[] }>(path + "conversations/" + id + "/", { signal }),
  chat: (question: string, conversation_id: string | null, quick?: Quick, signal?: AbortSignal) =>
    http.post<Answer & { conversation_id: string }>(path + "chat/", { question, conversation_id, quick, structured: true, plan_b: true,
      deep: /\b(strategy|deep analysis|business plan|growth plan|expansion plan|strategic plan)\b/i.test(question) }, { timeout: 48_000, signal }),
  voice: (sdp: string, signal: AbortSignal) =>
    http.post<Voice>(path + "voice/", { sdp }, { signal, timeout: 22_000 }),
  tool: (lease: string, name: string, args: Record<string, unknown>, signal: AbortSignal) =>
    http.post<unknown>(path + "tool/", { lease, name, arguments: args }, { signal, timeout: 48_000 }),
  usage: (lease: string, responseId: string, usage: VoiceUsage) =>
    http.post(path + "voice/usage/", {
      lease,
      response_id: responseId,
      input_tokens: usage.input_tokens,
      output_tokens: usage.output_tokens,
      input_audio_tokens: usage.input_token_details?.audio_tokens,
      output_audio_tokens: usage.output_token_details?.audio_tokens,
      cached_text_tokens: usage.input_token_details?.cached_tokens_details?.text_tokens,
      cached_audio_tokens: usage.input_token_details?.cached_tokens_details?.audio_tokens,
    }),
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
