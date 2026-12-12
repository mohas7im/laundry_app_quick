import { formatMoney, shopDateFormat } from "@/lib/format"
import type { Dashboard } from "./dashboard-api"

export const count = new Intl.NumberFormat("en-AE").format
export const amount = (value: string | number) => formatMoney(value).slice(4)
export const day = shopDateFormat({ day: "numeric", month: "short" }).format
export const month = shopDateFormat({ month: "long" }).format
export const shortMonth = shopDateFormat({ month: "short" }).format
export const initials = (name: string) => name.trim().split(/\s+/).slice(0, 2).map((word) => word.charAt(0)).join("").toUpperCase()
export const diff = (current: string, previous: string) =>
  Number(previous) > 0 ? Math.round(100 * (Number(current) / Number(previous) - 1)) : null

export function newComparison(data: Dashboard) {
  const previous = month(new Date(data.charts.monthly.at(-2)!.date))
  const change = data.customers.new - data.people.new_last_month
  return change === 0 ? "Same as " + previous : count(Math.abs(change)) + (change > 0 ? " more" : " fewer") + " than " + previous
}
