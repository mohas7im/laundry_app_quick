export type CustomerType = "individual" | "company"

// Mirrors customers.serializers.CustomerSerializer
export interface Customer {
  id: string
  name: string
  /** A person or a company; the owner's reports split money owed by it. */
  customer_type: CustomerType
  /** Stored normalised, e.g. "+971501234567". */
  phone: string
  email: string
  address: string
  /** e.g. "No starch", "Call before delivery". */
  notes: string
  /** One value per preference list, e.g. { PREF_SHIRT: "boxed", PREF_STARCH: "none" }. */
  preferences: Record<string, string>
  /** e.g. "Shirt: Boxed / Starch: No starch" */
  preferences_text: string
  /** Their own price list (null = the default one). */
  price_list: string | null
  price_list_name: string
  /** Applied to every order, e.g. "10.00". */
  discount_percent: string
  /** Where the customer was registered (the active branch at the time). */
  branch: string
  branch_name: string
  /** What the customer still owes over their orders, e.g. "21.00". */
  balance: string
  created_at: string
  updated_at: string
}

/** What the form sends on create/update; the server sets id, branch and dates. */
export type CustomerRequest = Pick<
  Customer,
  "name" | "customer_type" | "phone" | "email" | "address" | "notes" | "preferences" | "price_list" | "discount_percent"
>

/** A preference question and its options (Common Masters PREF_*). */
export interface PreferenceList {
  code: string
  name: string
  options: { code: string; name: string }[]
}

/** GET /api/customers/options/ — what the customer form offers. */
export interface CustomerOptions {
  price_lists: { id: string; name: string; is_default: boolean }[]
  preferences: PreferenceList[]
  /** May this user change an existing customer's type? (owner and supervisors; the server checks on save) */
  can_change_type: boolean
}

/** GET /api/customers/<id>/summary/: orders of the active branch, cancelled ones left out. */
export interface CustomerSummary {
  orders: number
  cancelled_orders: number
  in_workshop: number
  ready: number
  total_ordered: string
  total_paid: string
  average_order: string
  /** What they owe over every branch: the same figure as in the customer list, and what Settle takes. */
  balance: string
  /** The part of `balance` on orders of other branches. */
  due_other_branches: string
  /** Orders of this branch with money due. */
  unpaid_orders: number
  first_order_at: string | null
  last_order_at: string | null
  days_since_last_order: number | null
  /** On average they come every … days; null until the second order. */
  days_between_orders: number | null
  popular_items: { item_name: string; orders: number }[]
}

/** GET /api/customers/<id>/payments/ */
export interface CustomerPayment {
  id: string
  kind: "payment" | "refund"
  amount: string
  method: string
  method_name: string
  reason: string
  order: string
  order_number: string
  received_by_name: string
  created_at: string
}
