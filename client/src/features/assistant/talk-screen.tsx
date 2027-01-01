import { Keyboard, PhoneOff } from "lucide-react"
import type { RefObject } from "react"

import { Button } from "@/components/ui/button"
import type { Mood } from "./api"
import { Robot, type RobotMood } from "./robot"
import type { Language, TalkState } from "./use-talk"

const faces: Record<TalkState, RobotMood> = {
  off: "idle", starting: "surprised", listening: "listening", hearing: "thinking", thinking: "thinking", speaking: "speaking",
}
const words = {
  en: {
    titles: { off: "", starting: "Getting ready", listening: "I'm listening, Boss", hearing: "Got it", thinking: "Let me check", speaking: "" },
    goOn: "Go on, Boss", ask: "Ask me about sales, money, orders or customers.",
    chat: "See it in chat", end: "End", tap: "Tap my face to stop me.", talk: "Just talk. I answer when you stop.",
  },
  ml: {
    titles: { off: "", starting: "തയ്യാറാകുന്നു", listening: "പറയൂ ബോസ്", hearing: "കേട്ടു", thinking: "നോക്കട്ടെ", speaking: "" },
    goOn: "പറയൂ ബോസ്", ask: "സെയിൽസ്, പണം, ഓർഡർ, കസ്റ്റമർ, എന്തും ചോദിക്കാം.",
    chat: "ചാറ്റിൽ കാണാം", end: "നിർത്താം", tap: "നിർത്താൻ എൻ്റെ മുഖത്ത് തൊടൂ.", talk: "സംസാരിച്ചോളൂ. നിർത്തുമ്പോൾ ഞാൻ മറുപടി തരാം.",
  },
} satisfies Record<Language, { titles: Record<TalkState, string> } & Record<string, unknown>>

export function TalkScreen({ language, speak, state, mood, heard, spoken, error, face, interrupt, close }: {
  language: Language; speak: (language: Language) => void; state: TalkState; mood?: Mood; heard: string; spoken: string; error: string
  face: RefObject<HTMLDivElement | null>; interrupt: () => void; close: () => void
}) {
  const text = words[language]
  // After an answer he sees how it went, until he speaks again.
  const resting = state === "listening" && spoken && (mood === "happy" || mood === "concerned")
  return <div className="assistant-talk" role="dialog" aria-modal="true" aria-label="Talking with Comfort Assistant" data-state={state} lang={language}>
    <div className="assistant-talk-language" role="group" aria-label="Language">
      {(["en", "ml"] as const).map((each) => <button key={each} type="button" lang={each} aria-pressed={language === each}
        onClick={() => speak(each)}>{each === "en" ? "English" : "മലയാളം"}</button>)}
    </div>
    <div className="assistant-talk-face" ref={face}>
      <Robot size={230} mood={resting ? mood : faces[state]} onClick={interrupt}
        label={state === "speaking" || state === "thinking" ? "Stop and listen to me" : "Comfort Assistant"} />
    </div>
    <p className="assistant-talk-title" role="status">{state === "listening" && heard.endsWith("…") ? text.goOn : text.titles[state]}</p>
    {heard && <p className="assistant-talk-heard">“{heard}”</p>}
    <p className="assistant-talk-spoken" aria-live="polite">{error || spoken || (state === "listening" && !heard ? text.ask : "")}</p>
    <div className="assistant-talk-actions">
      <Button type="button" variant="outline" onClick={close}><Keyboard aria-hidden="true" />{text.chat}</Button>
      <Button type="button" className="assistant-talk-end" onClick={close}><PhoneOff aria-hidden="true" />{text.end}</Button>
    </div>
    <small>{state === "speaking" ? text.tap : text.talk}</small>
  </div>
}
