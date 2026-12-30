import { useCallback, useState } from "react"
import { BanknoteIcon, PencilIcon, PhoneIcon, PlusIcon } from "lucide-react"
import { useNavigate } from "react-router"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Spinner } from "@/components/ui/spinner"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { getOrders } from "@/features/orders/services/order.service"
import type { OrderSearchRow } from "@/features/orders/types"
import { MoneyDialog } from "@/features/payments/components/money-dialog"
import { settleCustomer } from "@/features/payments/services/payments.service"
import { getApiErrorMessage } from "@/lib/api/errors"
import { useAuth } from "@/lib/auth/use-auth"
import { formatMoney } from "@/lib/format"
import { useRecords } from "@/lib/use-records"
import { getCustomer, getCustomerPayments, getCustomerSummary } from "../services/customer.service"
import type { Customer, CustomerPayment, CustomerSummary } from "../types"
import { CustomerFormDialog } from "./customer-form-dialog"
import type { CustomerProfileProps } from "./customer-profile-button"
import { ProfileDetails, ProfileFigures, ProfileOrders, ProfilePayments } from "./customer-profile-parts"

type Profile = { customer: Customer; summary: CustomerSummary; orders: OrderSearchRow[]; payments: CustomerPayment[] }

/** Everything about one customer in one window: figures, orders, what is not paid, payments and details. */
export default function CustomerProfileDialog({
  customerId,
  name,
  onChanged,
  duringOrder,
  onClose,
}: CustomerProfileProps & { onClose: () => void }) {
  const navigate = useNavigate()
  const { can } = useAuth()
  const seesPayments = can("payments.view")
  const load = useCallback(async (): Promise<Profile> => {
    const [customer, summary, orders, payments] = await Promise.all([
      getCustomer(customerId),
      getCustomerSummary(customerId),
      getOrders({ customer: customerId }),
      seesPayments ? getCustomerPayments(customerId) : [],
    ])
    return { customer, summary, orders, payments }
  }, [customerId, seesPayments])
  const profile = useRecords(load, null as Profile | null)
  const [settling, setSettling] = useState(false)
  const [editing, setEditing] = useState(false)
  const [dirty, setDirty] = useState(false)

  function changed() {
    void profile.reload()
    setDirty(true)
  }

  /** The page behind is refreshed on closing: a refreshed table can go back to its first page and drop this window. */
  function close() {
    onClose()
    if (dirty) onChanged?.()
  }

  const data = profile.data
  const owes = Number(data?.summary.balance ?? 0) > 0
  const unpaid = data?.orders.filter((o) => o.status !== "cancelled" && Number(o.balance) > 0) ?? []

  return (
    <Dialog open onOpenChange={(open) => !open && close()}>
      <DialogContent className="flex h-[92svh] flex-col gap-3 overflow-hidden sm:h-[85svh] sm:max-w-4xl">
        <DialogHeader className="pr-10">
          <DialogTitle className="flex flex-wrap items-center gap-2 text-xl">
            {data?.customer.name ?? name}
            {data?.customer.customer_type === "company" && <Badge variant="secondary">Company</Badge>}
          </DialogTitle>
          <DialogDescription className="sr-only">Orders, payments and details of this customer</DialogDescription>
          {data && (
            <div className="flex flex-wrap items-center gap-2">
              {owes && can("payments.create") && (
                <Button size="lg" className="h-10" onClick={() => setSettling(true)}>
                  <BanknoteIcon data-icon="inline-start" />
                  Settle {formatMoney(data.summary.balance)}
                </Button>
              )}
              {!duringOrder && can("orders.create") && (
                <Button size="lg" className="h-10" variant="outline" onClick={() => navigate(`/orders/new?customer=${customerId}`)}>
                  <PlusIcon data-icon="inline-start" />
                  New order
                </Button>
              )}
              <Button
                size="lg" className="h-10"
                variant="outline"
                nativeButton={false}
                render={<a href={`tel:${data.customer.phone}`} aria-label={`Call ${data.customer.name}`} />}
              >
                <PhoneIcon data-icon="inline-start" />
                <span className="tabular-nums">{data.customer.phone}</span>
              </Button>
              {can("customers.edit") && (
                <Button size="lg" className="h-10" variant="outline" onClick={() => setEditing(true)}>
                  <PencilIcon data-icon="inline-start" />
                  Edit
                </Button>
              )}
            </div>
          )}
        </DialogHeader>

        {profile.loading ? (
          <div role="status" className="flex flex-1 items-center justify-center gap-2 text-muted-foreground">
            <Spinner />
            Loading…
          </div>
        ) : !data ? (
          <div role="alert" className="grid flex-1 place-content-center justify-items-center gap-3">
            {getApiErrorMessage(profile.error)}
            <Button variant="outline" onClick={profile.retry}>
              Try again
            </Button>
          </div>
        ) : (
          <div className="min-h-0 flex-1 overflow-y-auto">
            <ProfileFigures summary={data.summary} />
            <Tabs defaultValue="orders" className="mt-4">
              <TabsList className="sticky top-0 z-10 h-11! w-full">
                <TabsTrigger value="orders">Orders</TabsTrigger>
                <TabsTrigger value="unpaid">Not paid{unpaid.length > 0 && ` (${unpaid.length})`}</TabsTrigger>
                {seesPayments && <TabsTrigger value="payments">Payments</TabsTrigger>}
                <TabsTrigger value="details">Details</TabsTrigger>
              </TabsList>
              <TabsContent value="orders">
                <ProfileOrders orders={data.orders} newTab={duringOrder} empty="No orders at this branch yet." />
              </TabsContent>
              <TabsContent value="unpaid">
                <ProfileOrders orders={unpaid} newTab={duringOrder} empty="Everything here is paid." />
                {Number(data.summary.due_other_branches) > 0 && (
                  <p className="mt-2 text-muted-foreground">
                    {formatMoney(data.summary.due_other_branches)} more is due at another branch. Settle covers both.
                  </p>
                )}
              </TabsContent>
              {seesPayments && (
                <TabsContent value="payments">
                  <ProfilePayments payments={data.payments} newTab={duringOrder} />
                </TabsContent>
              )}
              <TabsContent value="details">
                <ProfileDetails customer={data.customer} summary={data.summary} />
              </TabsContent>
            </Tabs>
          </div>
        )}

        {data && (
          <>
            <CustomerFormDialog open={editing} onOpenChange={setEditing} customer={data.customer} onSaved={changed} />
            <MoneyDialog
              open={settling}
              onOpenChange={setSettling}
              title={`Settle ${data.customer.name}'s balance`}
              description={`Owes ${formatMoney(data.summary.balance)} on unpaid orders. The payment goes to the oldest orders first.`}
              maxAmount={data.summary.balance}
              submitLabel={(amount) => `Take ${amount}`}
              onSubmit={async (amount, method) => {
                await settleCustomer(customerId, amount, method)
                toast.success(`${formatMoney(amount)} received from ${data.customer.name}`)
                changed()
              }}
            />
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}
