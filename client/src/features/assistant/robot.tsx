import { useEffect, useId, useState, type CSSProperties, type ReactNode } from "react"
import type { Mood } from "./api"

export type RobotMood = Mood | "idle" | "reading" | "thinking" | "listening" | "speaking" | "sleepy" | "surprised"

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

const LIGHT = "#A6ECFF"
const line = { stroke: LIGHT, fill: "none", strokeLinecap: "round" as const, strokeLinejoin: "round" as const }

/** The face on a 68 x 46 screen. Eyes at x 20 and 48, mouth at x 34. */
function Face({ mood }: { mood: RobotMood }) {
  const eyes = (rx: number, ry: number, y = 20) => <>
    <ellipse className="assistant-eye" cx="20" cy={y} rx={rx} ry={ry} />
    <ellipse className="assistant-eye" cx="48" cy={y} rx={rx} ry={ry} />
  </>
  const shine = <g fill="#FFFFFF" opacity=".9"><circle cx="22.4" cy="17" r="1.9" /><circle cx="50.4" cy="17" r="1.9" /></g>
  const look = (content: ReactNode) => <g className="assistant-robot-gaze" fill={LIGHT}>{content}</g>
  switch (mood) {
    case "happy":
      return <>
        {look(<g {...line} strokeWidth="4"><path d="M13.5 22.5q6.5-9 13 0" /><path d="M41.5 22.5q6.5-9 13 0" /></g>)}
        <path d="M25 30q9 11.5 18 0z" fill={LIGHT} stroke={LIGHT} strokeWidth="2" strokeLinejoin="round" />
        <path d="M30 35.6q4-2.6 8 0q-4 3.4-8 0z" fill="#F59CB1" />
      </>
    case "concerned":
      return <>
        {look(<>{eyes(5.4, 6.2, 22)}{shine}</>)}
        <g {...line} strokeWidth="2.6"><path d="M12.5 13.5l10.5-4" /><path d="M55.5 13.5l-10.5-4" /></g>
        <path d="M27 37q7-5 14 0" {...line} strokeWidth="2.8" />
        <path className="assistant-sweat" d="M60 9q4.4 6 0 8.4q-4.4-2.4 0-8.4z" fill="#7FC8FF" />
      </>
    case "thinking":
      return <>
        {look(<>{eyes(5.6, 6.2, 21)}<path d="M43 10.5q5-3.4 10 -.6" {...line} strokeWidth="2.4" /></>)}
        <g className="assistant-robot-dots" fill={LIGHT}><circle cx="27" cy="36" r="2" /><circle cx="34" cy="36" r="2" /><circle cx="41" cy="36" r="2" /></g>
      </>
    case "listening":
      return <>
        {look(<>{eyes(7, 8.6)}{shine}</>)}
        <path d="M30 35.5q4 3 8 0" {...line} strokeWidth="2.6" />
      </>
    case "speaking":
      return <>
        {look(<>{eyes(6, 7.2)}{shine}</>)}
        <ellipse className="assistant-mouth" cx="34" cy="35" rx="7" ry="5" fill={LIGHT} />
      </>
    case "surprised":
      return <>
        {look(<>{eyes(7, 9)}{shine}</>)}
        <circle cx="34" cy="36.5" r="3.6" {...line} strokeWidth="2.6" />
      </>
    case "sleepy":
      return <>
        {look(<g {...line} strokeWidth="3.4"><path d="M13.5 20q6.5 5.5 13 0" /><path d="M41.5 20q6.5 5.5 13 0" /></g>)}
        <circle cx="34" cy="35" r="2.6" {...line} strokeWidth="2.4" />
      </>
    default:
      return <>
        {look(<>{eyes(6, 7.2)}{shine}</>)}
        <path d="M26 33.5q8 6 16 0" {...line} strokeWidth="2.8" />
      </>
  }
}

export function RobotAvatar({ mood = "neutral", size = 38 }: { mood?: RobotMood; size?: number }) {
  const blink = useBlink()
  return <svg className="assistant-avatar" data-blink={blink} data-mood={mood} width={size} height={size} viewBox="0 0 40 40" aria-hidden="true">
    <circle cx="20" cy="20" r="20" fill={mood === "concerned" ? "#FDEFE2" : mood === "happy" ? "#E2F5EC" : "#E8ECFD"} />
    <rect x="4.5" y="9" width="31" height="23" rx="10" fill="#1E2A78" />
    <g transform="translate(4.5 10) scale(.456)"><Face mood={mood} /></g>
  </svg>
}

export function Robot({ mood = "idle", gaze = 0, onClick, label = "Wave to Comfort Assistant", size = 150 }: {
  mood?: RobotMood; gaze?: number; onClick?: () => void; label?: string; size?: number
}) {
  const id = useId()
  const blink = useBlink()
  const [wave, setWave] = useState(0)
  const body = "url(#" + id + "-body)"
  return <button className="assistant-mascot-button" type="button" aria-label={label}
    onClick={() => { setWave((n) => n + 1); onClick?.() }}>
    <svg key={wave} className="assistant-mascot" data-mood={mood} data-wave={wave > 0} data-blink={blink}
      style={{ "--gaze": gaze + "px" } as CSSProperties} width={size} height={size * .92} viewBox="0 0 150 138" aria-hidden="true">
      <defs>
        <linearGradient id={id + "-body"} x2="0" y2="1"><stop stopColor="#FFFFFF" /><stop offset="1" stopColor="#E9EDFB" /></linearGradient>
        <linearGradient id={id + "-face"} x2="1" y2="1"><stop stopColor="#2B3899" /><stop offset="1" stopColor="#141C5C" /></linearGradient>
      </defs>
      <ellipse cx="75" cy="131" rx="36" ry="4.5" fill="#D5DAF1" />
      <path className="assistant-spark" d="M127 20l2.6 7.4 7.4 2.6-7.4 2.6-2.6 7.4-2.6-7.4-7.4-2.6 7.4-2.6z" fill="#7C8BEA" />
      <path className="assistant-spark" d="M14 30l1.8 5.2 5.2 1.8-5.2 1.8-1.8 5.2-1.8-5.2-5.2-1.8 5.2-1.8z" fill="#F2B777" />
      {mood === "sleepy" && <g className="assistant-zzz" fill="#7C8BEA" fontWeight="700"><text x="122" y="38" fontSize="13">z</text><text x="132" y="24" fontSize="17">z</text></g>}
      {mood === "listening" && <g className="assistant-waves" {...line} stroke="#7C8BEA" strokeWidth="3">
        <path d="M12 48q-6 10 0 20" /><path d="M4 42q-9 16 0 32" /><path d="M138 48q6 10 0 20" /><path d="M146 42q9 16 0 32" /></g>}
      <g className="assistant-robot-float">
        <path className="assistant-wave" d="M96 107q15 0 21-16" stroke="#5567E0" strokeWidth="5" fill="none" strokeLinecap="round" />
        <path d="M75 21V11" stroke="#A9B3E4" strokeWidth="3" strokeLinecap="round" />
        <circle className="assistant-antenna" cx="75" cy="8" r="5" fill={mood === "concerned" ? "#F0A04B" : mood === "happy" ? "#2FB57C" : "#5567E0"} />
        <rect className="assistant-ear" x="19" y="46" width="13" height="24" rx="6.5" fill="#5567E0" />
        <rect className="assistant-ear" x="118" y="46" width="13" height="24" rx="6.5" fill="#5567E0" />
        <rect x="29" y="20" width="92" height="75" rx="31" fill={body} stroke="#D5DBF3" strokeWidth="1.5" />
        <rect x="41" y="33" width="68" height="46" rx="21" fill={"url(#" + id + "-face)"} />
        <g transform="translate(41 33)"><Face mood={mood} />
          <circle cx="9" cy="31" r="3.2" fill="#F59CB1" opacity={mood === "happy" ? .9 : .5} />
          <circle cx="59" cy="31" r="3.2" fill="#F59CB1" opacity={mood === "happy" ? .9 : .5} />
        </g>
        <rect x="52" y="97" width="46" height="29" rx="14" fill={body} stroke="#D5DBF3" strokeWidth="1.5" />
      </g>
    </svg>
  </button>
}
