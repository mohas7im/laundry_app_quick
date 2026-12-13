import { ENDPOINTS } from "@/lib/api/endpoints"
import { http, type Page } from "@/lib/api/http"

const path = ENDPOINTS.owner.assistant
export type Coverage = { coverage: string[]; as_of: string }
export type Point = { date: string; sales: string }
export type Chart = Coverage & { data: { period: string; granularity: string; points: Point[] } }
export type FactProposal = { key: string; label: string; value: string; confirmation: string }
export type Answer = Coverage & { answer: string; charts: Chart[]; fact_proposals: FactProposal[] }
export type Quick = "sales" | "money" | "attention"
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

export const assistantApi = {
  chat: (question: string, history: { role: "user" | "assistant"; content: string }[], quick?: Quick) =>
    http.post<Answer>(path + "chat/", { question, history, quick }, { timeout: 48_000 }),
  voice: (sdp: string, signal: AbortSignal) =>
    http.post<Voice>(path + "voice/", { sdp }, { signal, timeout: 22_000 }),
  tool: (lease: string, name: string, args: Record<string, unknown>, signal: AbortSignal) =>
    http.post<unknown>(path + "tool/", { lease, name, arguments: args }, { signal, timeout: 48_000 }),
  usage: (lease: string, responseId: string, input: number, output: number) =>
    http.post(path + "voice/usage/", { lease, response_id: responseId, input_tokens: input, output_tokens: output }),
  facts: (page: number) => http.get<Page<Fact>>(path + "facts/", { params: { page_number: page, page_size: 20 } }),
  confirmFact: (confirmation: string) => http.post<Fact>(path + "facts/confirm/", { confirmation }),
  saveFact: (value: FactInput, id?: number) => id
    ? http.patch<Fact>(path + "facts/" + id + "/", value)
    : http.post<Fact>(path + "facts/", value),
  ideas: (page: number) => http.get<Page<Idea>>(path + "ideas/", { params: { page_number: page, page_size: 20 } }),
  saveIdea: (value: IdeaInput) => http.post<Idea>(path + "ideas/", value),
  share: (id: number) => http.post<Idea>(path + "ideas/" + id + "/share/"),
}
