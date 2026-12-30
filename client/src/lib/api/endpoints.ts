// Every API path in one place. Callers use these instead of typing URLs.
// Django URLs end with a trailing slash — keep it, or Django will 404/redirect.
//
//   auth   → /api/auth/*   session management (JWT in HttpOnly cookies)
//   admin  → branches, roles, permissions, users, menus
//   branch → customers (counter work, permissions of the active branch)
//   catalogue → services, items, price lists, prices, upcharges

type Id = string | number

// Use for each new resource, e.g. `customers: crud("/api/customers")`.
export const crud = (base: string) => ({
  list: `${base}/`,
  byId: (id: Id) => `${base}/${id}/`,
})

export const ENDPOINTS = {
  auth: {
    csrf: "/api/auth/csrf/",
    login: "/api/auth/login/",
    logout: "/api/auth/logout/",
    refresh: "/api/auth/refresh/",
    me: "/api/auth/me/",
    switchBranch: "/api/auth/switch-branch/",
    changePassword: "/api/auth/change-password/",
    // owner sign-in with Google: `google` says if it is switched on; `googleStart` is a page visit, not an API call
    google: "/api/auth/google/",
    googleStart: "/api/auth/google/start/",
    // forgot password (code goes to the owner's email) and the owner's own email verification
    forgotPassword: "/api/auth/forgot-password/",
    forgotPasswordConfirm: "/api/auth/forgot-password/confirm/",
    ownerEmail: "/api/auth/owner-email/",
    ownerEmailSendCode: "/api/auth/owner-email/send-code/",
    ownerEmailVerify: "/api/auth/owner-email/verify/",
  },
  owner: {
    dashboard: crud("/api/owner/dashboard"),
    assistant: "/api/owner/assistant/",
    googleEmails: crud("/api/owner/google-emails"),
    setPassword: (userId: Id) => `/api/owner/users/${userId}/set-password/`,
  },

  branches: crud("/api/branches"),
  roles: crud("/api/roles"),
  permissions: {
    matrix: "/api/permissions/",
    role: (roleId: Id) => `/api/permissions/roles/${roleId}/`,
  },
  menus: { ...crud("/api/menus"), my: "/api/menus/my/" },
  users: crud("/api/users"),
  customers: {
    ...crud("/api/customers"),
    options: "/api/customers/options/",
    summary: (id: Id) => `/api/customers/${id}/summary/`,
    payments: (id: Id) => `/api/customers/${id}/payments/`,
  },
  orders: {
    ...crud("/api/orders"),
    pay: (id: Id) => `/api/orders/${id}/pay/`,
    refund: (id: Id) => `/api/orders/${id}/refund/`,
    cancel: (id: Id) => `/api/orders/${id}/cancel/`,
  },
  payments: { list: "/api/payments/" },
  dashboard: "/api/dashboard/",
  company: "/api/company/",
  reports: { daily: "/api/reports/daily/", ordersCsv: "/api/reports/orders.csv" },
  customerBalance: {
    balance: (id: Id) => `/api/customers/${id}/balance/`,
    settle: (id: Id) => `/api/customers/${id}/settle/`,
  },
  shifts: {
    list: "/api/shifts/",
    byId: (id: Id) => `/api/shifts/${id}/`,
    current: "/api/shifts/current/",
    open: "/api/shifts/open/",
    close: "/api/shifts/close/",
  },
  pos: { catalogue: "/api/pos/catalogue/" },
  production: { board: "/api/production/", move: "/api/production/move/" },
  collection: { list: "/api/collection/", collect: "/api/collection/collect/" },
  // catalogue & pricing
  services: crud("/api/services"),
  items: crud("/api/items"),
  priceLists: crud("/api/price-lists"),
  prices: {
    grid: (priceListId: Id) => `/api/prices/${priceListId}/`,
    history: (priceListId: Id) => `/api/prices/${priceListId}/history/`,
  },
  catalogueImport: "/api/catalogue/import/",
  upcharges: crud("/api/upcharges"),
  // lookup lists (common masters)
  commonMasterTypes: crud("/api/common-master-types"),
  commonMasters: crud("/api/common-masters"),
} as const
