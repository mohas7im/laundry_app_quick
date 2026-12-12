import { baseApi } from "@/lib/api/base-api"
import { ENDPOINTS } from "@/lib/api/endpoints"
import type { Page } from "@/lib/api/http"

export type Period = "today" | "week" | "month"
export type CustomerGroup = "company" | "individual" | "lapsed" | "new" | "debtors"
export type SalesPeriod = {
  from: string
  until: string
  sales: string
  orders: number
  customers: number
  average_order: string
  paid: string
  pending: string
}
export type CustomerRow = {
  id: string
  name: string
  customer_type: "company" | "individual"
  phone: string
  amount: string
  date: string
  days: number
  bills: number
  orders: number
}
export type Point = { date: string; sales: string }
export type Dashboard = {
  as_of: string
  periods: Record<Period | "last_weekday" | "last_week" | "last_month", SalesPeriod>
  collections: Record<"company" | "individual", { amount: string; bills: number }>
  customers: Record<"lapsed" | "new", number>
  people: {
    returning: number
    new_last_month: number
    lapsed_spend: string
    new: CustomerRow[]
    lapsed: CustomerRow[]
    top: CustomerRow[]
  }
  receivables: { amount: string; customers: number; bills: number; aging: string[]; top: CustomerRow[] }
  shop: { in_production: number; ready: number; stale: number; stale_paid: string }
  charts: Record<Period, Point[]> & {
    monthly: { date: string; amount: string }[]
    projected: string
    weekday_averages: string[]
    best_day: Point
    weekend_share: number
    services: { name: string; amount: string; previous: string }[]
    payments: { method: string; amount: string }[]
  }
}

export const { useGetOwnerDashboardQuery, useGetDashboardCustomersQuery } = baseApi.injectEndpoints({
  endpoints: (build) => ({
    getOwnerDashboard: build.query<Dashboard, void>({
      query: () => ENDPOINTS.owner.dashboard.list,
    }),
    getDashboardCustomers: build.query<Page<CustomerRow>, { group: CustomerGroup; page: number }>({
      query: ({ group, page }) => ({
        url: ENDPOINTS.owner.dashboard.byId(group),
        params: { page_number: page },
      }),
      keepUnusedDataFor: 0,
    }),
  }),
})
