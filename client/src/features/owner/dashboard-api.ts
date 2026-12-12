import { baseApi } from "@/lib/api/base-api"
import { ENDPOINTS } from "@/lib/api/endpoints"
import type { Page } from "@/lib/api/http"

export type CustomerGroup = "company" | "individual" | "lapsed" | "new"

export type SalesPeriod = {
  sales: string
  orders: number
  paid: string
  pending: string
  until: string
}

type Dashboard = {
  as_of: string
  periods: Record<"today" | "week" | "month" | "last_weekday", SalesPeriod>
  collections: Record<"company" | "individual", { amount: string; bills: number }>
  customers: Record<"lapsed" | "new", number>
}

type CustomerRow = { id: string; name: string } & (
  { amount: string; bills: number } | { date: string }
)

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
