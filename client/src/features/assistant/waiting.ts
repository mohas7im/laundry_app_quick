/** What the assistant says and asks at once, while the real answer is being prepared. No model call, so no waiting. */
export type SmallQuestion = { ask: string; choices: { label: string; prompt?: string }[] }
type Topic = { match: RegExp; lines: string[]; small?: SmallQuestion }

const no = { label: "No, just this" }
const topics: Topic[] = [
  {
    match: /\b(should (i|we)|advice|advise|ideas?|plan|grow\w*|improve|increase|how (can|do) (i|we)|more (sales|customers|orders))\b/i,
    lines: ["Let me think about that properly, Boss.", "Good one, Boss. Give me a few seconds to think."],
    small: { ask: "Ideas that cost nothing, or can we spend a little?", choices: [
      { label: "Free ideas only", prompt: "Give me the best ideas that cost nothing." },
      { label: "We can spend a little", prompt: "Give me the best ideas with a small budget." }] },
  },
  {
    match: /\b(unpaid|due|owe|owes|pay|paid|money|collect|pending|balance)\b/i,
    lines: ["Checking who still has to pay, Boss.", "Looking at the open bills, Boss."],
    small: { ask: "Shall I also write a friendly reminder for them?", choices: [
      { label: "Yes, write one", prompt: "Write a short, friendly payment reminder I can send to these customers." }, no] },
  },
  {
    match: /\b(late|overdue|ready|production|pickup|collection|deliver\w*)\b/i,
    lines: ["Walking through the open orders, Boss.", "Checking the racks, Boss."],
    small: { ask: "Do you also want to know why they are late?", choices: [
      { label: "Yes, tell me why", prompt: "What does the history tell us about why these orders are late?" }, no] },
  },
  {
    match: /\b(customers?|clients?|lapsed|new people)\b/i,
    lines: ["Looking through the customers, Boss.", "Let me see who came, Boss."],
    small: { ask: "Shall I also find the ones who stopped coming?", choices: [
      { label: "Yes, find them", prompt: "Which customers stopped coming, and how do we win them back?" }, no] },
  },
  {
    match: /\b(staff|cashier|team|employees?)\b/i,
    lines: ["Checking the team's work, Boss."],
    small: { ask: "This week, or the whole last month?", choices: [
      { label: "Last month too", prompt: "And how did each staff member do last month?" }, { label: "This week is fine" }] },
  },
  {
    match: /\b(sales?|today|yesterday|week|month|revenue|statement|report)\b/i,
    lines: ["Adding up the sales, Boss.", "Opening the books, Boss."],
    small: { ask: "Shall I compare it with the period before too?", choices: [
      { label: "Yes, compare", prompt: "Compare that with the period before. What changed?" }, no] },
  },
  {
    match: /\b(profit|cost|rent|salar\w+|expenses?|break.?even)\b/i,
    lines: ["Let me work on that, Boss."],
  },
]
const general = ["Let me look, Boss.", "One moment, Boss.", "Good question. Let me check."]

const malayalam = [
  { match: /പണം|കിട്ടാന|തരാന|ബിൽ|പേയ്|ബാക്കി/, line: "ആരാണ് തരാനുള്ളത് എന്ന് നോക്കട്ടെ, ബോസ്." },
  { match: /സെയിൽ|റിപ്പോർട്ട്|കണക്ക്|വരുമാന|ഇന്ന്|ഇന്നലെ|മാസ|ആഴ്ച/, line: "കണക്ക് ഒന്ന് നോക്കട്ടെ, ബോസ്." },
  { match: /ഓർഡർ|ഡെലിവറി|റെഡി/, line: "ഓർഡറുകൾ ഒന്ന് നോക്കട്ടെ, ബോസ്." },
  { match: /./, line: "ഒരു നിമിഷം, ബോസ്." },
]

export const isMalayalam = (text: string) => /[\u0D00-\u0D7F]/.test(text)

export function waitingFor(question: string, turn: number): { line: string; small?: SmallQuestion } {
  if (isMalayalam(question)) return { line: malayalam.find(({ match }) => match.test(question))!.line }
  const topic = topics.find(({ match }) => match.test(question))
  const lines = topic?.lines ?? general
  return { line: lines[turn % lines.length], small: topic?.small }
}

/** Every line above, so that the voice can have them ready before they are needed. */
export const allLines = { en: [...general, ...topics.flatMap(({ lines }) => lines)], ml: malayalam.map(({ line }) => line) }
