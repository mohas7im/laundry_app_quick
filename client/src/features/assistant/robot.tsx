import { useEffect, useId, useState, type CSSProperties } from "react"
import type { Mood } from "./api"

type RobotMood = Mood | "idle" | "reading" | "thinking"

function useBlink() {
  const [blink, setBlink] = useState(false)
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return
    let timer: number
    function schedule() {
      timer = window.setTimeout(() => {
        setBlink(true)
        timer = window.setTimeout(() => { setBlink(false); schedule() }, Math.random() < .2 ? 310 : 135)
      }, 2_000 + Math.random() * 4_000)
    }
    schedule()
    return () => window.clearTimeout(timer)
  }, [])
  return blink
}

export function RobotAvatar({ mood }: { mood?: RobotMood }) {
  const blink = useBlink()
  return <svg className="assistant-avatar" data-blink={blink} data-mood={mood} width="38" height="38" viewBox="0 0 40 40" aria-hidden="true">
    <circle cx="20" cy="20" r="20" fill="#E8ECFD" />
    <rect x="7" y="9" width="26" height="23" rx="10" fill="#1E2A78" />
    <g className="assistant-avatar-eyes" fill="#A6ECFF">
      <ellipse className="assistant-eye" cx="16" cy="20" rx="2.6" ry="3.2" />
      <ellipse className="assistant-eye" cx="24" cy="20" rx="2.6" ry="3.2" />
    </g>
    <path d={mood === "concerned" ? "M17 27q3-1.8 6 0" : "M17 25.5q3 2.2 6 0"}
      stroke="#A6ECFF" strokeWidth="1.6" fill="none" strokeLinecap="round" />
  </svg>
}

export function Robot({ mood = "idle", gaze = 0 }: { mood?: RobotMood; gaze?: number }) {
  const id = useId()
  const blink = useBlink()
  const [wave, setWave] = useState(0)
  const body = "url(#" + id + "-body)"
  return <button className="assistant-mascot-button" type="button" onClick={() => setWave((n) => n + 1)}
    aria-label="Wave to Comfort Assistant">
    <svg key={wave} className="assistant-mascot" data-mood={mood} data-wave={wave > 0} data-blink={blink}
      style={{ "--gaze": gaze + "px" } as CSSProperties} width="150" height="138" viewBox="0 0 150 138" aria-hidden="true">
      <defs>
        <linearGradient id={id + "-body"} x2="0" y2="1"><stop stopColor="#FFFFFF" /><stop offset="1" stopColor="#E9EDFB" /></linearGradient>
        <linearGradient id={id + "-face"} x2="1" y2="1"><stop stopColor="#2B3899" /><stop offset="1" stopColor="#141C5C" /></linearGradient>
      </defs>
      <ellipse cx="75" cy="131" rx="36" ry="4.5" fill="#D5DAF1" />
      <path className="assistant-spark" d="M127 20l2.6 7.4 7.4 2.6-7.4 2.6-2.6 7.4-2.6-7.4-7.4-2.6 7.4-2.6z" fill="#7C8BEA" />
      <path className="assistant-spark" d="M14 30l1.8 5.2 5.2 1.8-5.2 1.8-1.8 5.2-1.8-5.2-5.2-1.8 5.2-1.8z" fill="#F2B777" />
      <g className="assistant-robot-float">
        <path className="assistant-wave" d="M96 107q15 0 21-16" stroke="#5567E0" strokeWidth="5" fill="none" strokeLinecap="round" />
        <path d="M75 21V11" stroke="#A9B3E4" strokeWidth="3" strokeLinecap="round" />
        <circle className="assistant-antenna" cx="75" cy="8" r="5" fill="#5567E0" />
        <rect x="19" y="46" width="13" height="24" rx="6.5" fill="#5567E0" />
        <rect x="118" y="46" width="13" height="24" rx="6.5" fill="#5567E0" />
        <rect x="29" y="20" width="92" height="75" rx="31" fill={body} stroke="#D5DBF3" strokeWidth="1.5" />
        <rect x="41" y="33" width="68" height="46" rx="21" fill={"url(#" + id + "-face)"} />
        <g className="assistant-robot-gaze" fill="#A6ECFF">
          <ellipse className="assistant-eye" cx="61" cy="53" rx="6" ry="7.2" />
          <ellipse className="assistant-eye" cx="89" cy="53" rx="6" ry="7.2" />
        </g>
        <path className="assistant-robot-smile" d={mood === "concerned" ? "M67 69q8-3 16 0" : "M67 66.5q8 5.5 16 0"}
          stroke="#A6ECFF" strokeWidth="2.6" fill="none" strokeLinecap="round" />
        <path className="assistant-robot-thought" d="M69 68h.1m6 0h.1m6 0h.1"
          stroke="#A6ECFF" strokeWidth="2.6" strokeLinecap="round" />
        <circle cx="50" cy="64" r="3.2" fill="#F59CB1" opacity=".55" />
        <circle cx="100" cy="64" r="3.2" fill="#F59CB1" opacity=".55" />
        <rect x="52" y="97" width="46" height="29" rx="14" fill={body} stroke="#D5DBF3" strokeWidth="1.5" />
      </g>
    </svg>
  </button>
}
