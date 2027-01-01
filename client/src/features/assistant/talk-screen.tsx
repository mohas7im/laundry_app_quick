import { Keyboard, PhoneOff } from "lucide-react"
import type { RefObject } from "react"

import { Button } from "@/components/ui/button"
import type { Mood } from "./api"
import { Robot, type RobotMood } from "./robot"
import type { TalkState } from "./use-talk"

const faces: Record<TalkState, RobotMood> = {
  off: "idle", starting: "surprised", listening: "listening", hearing: "thinking", thinking: "thinking", speaking: "speaking",
}
const titles: Record<TalkState, string> = {
  off: "", starting: "Getting ready", listening: "I'm listening, Boss", hearing: "Got it", thinking: "Let me check", speaking: "",
}

export function TalkScreen({ state, mood, heard, spoken, error, face, interrupt, close }: {
  state: TalkState; mood?: Mood; heard: string; spoken: string; error: string
  face: RefObject<HTMLDivElement | null>; interrupt: () => void; close: () => void
}) {
  // After an answer he sees how it went, until he speaks again.
  const resting = state === "listening" && spoken && (mood === "happy" || mood === "concerned")
  return <div className="assistant-talk" role="dialog" aria-modal="true" aria-label="Talking with Comfort Assistant" data-state={state}>
    <div className="assistant-talk-face" ref={face}>
      <Robot size={230} mood={resting ? mood : faces[state]} onClick={interrupt}
        label={state === "speaking" || state === "thinking" ? "Stop and listen to me" : "Comfort Assistant"} />
    </div>
    <p className="assistant-talk-title" role="status">{state === "listening" && heard.endsWith("…") ? "Go on, Boss" : titles[state]}</p>
    {heard && <p className="assistant-talk-heard">“{heard}”</p>}
    <p className="assistant-talk-spoken" aria-live="polite">{error || spoken || (state === "listening" && !heard ? "Ask me about sales, money, orders or customers." : "")}</p>
    <div className="assistant-talk-actions">
      <Button type="button" variant="outline" onClick={close}><Keyboard aria-hidden="true" />See it in chat</Button>
      <Button type="button" className="assistant-talk-end" onClick={close}><PhoneOff aria-hidden="true" />End</Button>
    </div>
    <small>{state === "speaking" ? "Tap my face to stop me." : "Just talk. I answer when you stop."}</small>
  </div>
}
