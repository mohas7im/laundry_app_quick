import type { LucideIcon } from "lucide-react"
import type { ReactNode } from "react"
import { initials } from "../dashboard-format"

const avatarColors = ["#2E3278", "#48A0D0", "#5A5FB0", "#6CB6DE", "#3E7FB0", "#7A7FC8"]

export function Avatar({ name, company }: { name: string; company?: boolean }) {
  const color = avatarColors[[...name].reduce((sum, char) => sum + char.charCodeAt(0), 0) % avatarColors.length]
  return <span aria-hidden="true" className={company ? "av co" : "av"} style={company ? undefined : { background: color }}>{initials(name)}</span>
}

export function IconTile({ icon: Icon, color = "sky" }: { icon: LucideIcon; color?: string }) {
  return <span className={"ico i-" + color}><Icon size={18} strokeWidth={2.2} aria-hidden="true" /></span>
}

export function CardHeading({ icon, color, title, detail, action }: {
  icon: LucideIcon; color?: string; title: string; detail?: string; action?: ReactNode
}) {
  return <div className="ch">
    <IconTile icon={icon} color={color} />
    <div><h2>{title}</h2>{detail && <p>{detail}</p>}</div>
    {action}
  </div>
}

export function DrumDecoration({ inner = false }: { inner?: boolean }) {
  return <svg className="drumbg" viewBox="0 0 240 240" aria-hidden="true">
    <circle cx="120" cy="120" r="110" fill="none" stroke="#48A0D0" strokeOpacity=".35" strokeWidth="18" />
    <circle cx="120" cy="120" r="78" fill="none" stroke="#A2D0E6" strokeOpacity=".25" strokeWidth="2" />
    {inner && <circle cx="120" cy="120" r="56" fill="#48A0D0" fillOpacity=".12" />}
  </svg>
}
