import { lazy, Suspense, useState } from "react"
import { CircleUserRoundIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { useAuth } from "@/lib/auth/use-auth"

const CustomerProfileDialog = lazy(() => import("./customer-profile-dialog"))

export type CustomerProfileProps = {
  customerId: string
  name: string
  /** Something was paid or edited in the window: refresh the page behind it (called on closing). */
  onChanged?: () => void
  /** Opened while an order is being taken: links open in a new tab, so the order is not lost. */
  duringOrder?: boolean
}

/** The person icon next to a customer's name: opens everything about them. */
export function CustomerProfileButton(props: CustomerProfileProps) {
  const { can } = useAuth()
  const [open, setOpen] = useState(false)
  if (!can("customers.view") || !can("orders.view")) return null
  return (
    <>
      <Button
        type="button"
        variant="secondary"
        size="icon"
        className="size-10 shrink-0 text-primary [&_svg]:size-5!"
        aria-label={`Everything about ${props.name}`}
        title="Customer details"
        onClick={() => setOpen(true)}
      >
        <CircleUserRoundIcon />
      </Button>
      {open && (
        <Suspense fallback={null}>
          <CustomerProfileDialog {...props} onClose={() => setOpen(false)} />
        </Suspense>
      )}
    </>
  )
}
