import { useEffect, useState } from "react"

import { buttonVariants } from "@/components/ui/button"
import { API_CONFIG } from "@/lib/api/config"
import { ENDPOINTS } from "@/lib/api/endpoints"
import { authService } from "@/lib/auth/auth.api"

/**
 * "Owner: Sign in with Google", under the normal login form. Shown only when the server
 * has Google sign-in switched on. A plain link: the browser leaves for Google and comes
 * back logged in (or to /login?google=<reason>).
 */
export function GoogleOwnerButton() {
  const [enabled, setEnabled] = useState(false)

  useEffect(() => {
    let current = true
    void authService.googleSignInEnabled().then((on) => {
      if (current) setEnabled(on)
    })
    return () => {
      current = false
    }
  }, [])

  if (!enabled) return null

  return (
    <a
      href={`${API_CONFIG.baseURL}${ENDPOINTS.auth.googleStart}`}
      className={buttonVariants({ variant: "outline", size: "lg", className: "w-full" })}
    >
      Owner: Sign in with Google
    </a>
  )
}
