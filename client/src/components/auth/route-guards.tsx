import { LoaderIcon } from "lucide-react"
import { lazy, Suspense } from "react"
import { Navigate, Outlet, useLocation } from "react-router"

import { ProfileIncomplete } from "@/features/owner/components/owner-email-verify"
import { ownerWorkspace } from "@/features/owner/workspace"
import { useAuth } from "@/lib/auth/use-auth"
import { LOGIN_PATH } from "@/lib/auth/session"

/** App start and the first load of a lazy page. */
export function FullPageSpinner() {
  return (
    <div className="flex min-h-svh items-center justify-center">
      <LoaderIcon className="size-6 animate-spin text-muted-foreground" aria-label="Loading" />
    </div>
  )
}

/** Logged-in users only; others go to /login?next=<here>. */
export function RequireAuth() {
  const { status } = useAuth()
  const location = useLocation()

  if (status === "loading") return <FullPageSpinner />
  if (status === "anonymous") {
    const next = encodeURIComponent(location.pathname + location.search)
    return <Navigate to={`${LOGIN_PATH}?next=${next}`} replace />
  }
  return <Outlet />
}

/** Logged-out users only (the login page); logged-in users go to the dashboard. */
export function RequireGuest() {
  const { status } = useAuth()

  if (status === "loading") return <FullPageSpinner />
  if (status === "authenticated") return <Navigate to="/" replace />
  return <Outlet />
}

const StaffDashboard = lazy(async () => {
  const { DashboardPage } = await import("@/features/dashboard/pages/dashboard-page")
  return { default: DashboardPage }
})

export function DashboardEntry({ shop = false }: { shop?: boolean }) {
  const { user } = useAuth()
  if (user?.is_owner && !shop && ownerWorkspace() === "boss") return <Navigate to="/owner" replace />
  return <Suspense fallback={<FullPageSpinner />}><StaffDashboard /></Suspense>
}

export function LegacyOwnerLink() {
  const { hash, search } = useLocation()
  return <Navigate to={{ pathname: "/owner", search, hash }} replace />
}

/** Users with this permission only; others go to the dashboard. */
export function RequirePermission({ permission }: { permission: string }) {
  const { can } = useAuth()
  if (!can(permission)) return <Navigate to="/" replace />
  return <Outlet />
}

/**
 * The owner only (the pages of the sidebar's Owner section); others go to the dashboard.
 * An owner who has not verified their email sees why the page is closed, and the form to fix it.
 */
export function RequireOwner() {
  const { user } = useAuth()
  if (!user?.is_owner) return <Navigate to="/" replace />
  if (!user.profile_complete) return <ProfileIncomplete />
  return <Outlet />
}
