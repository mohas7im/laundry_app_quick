// Client-side session helpers used by apiClient's response interceptor.
import { API_CONFIG } from "@/lib/api/config"
import { ENDPOINTS } from "@/lib/api/endpoints"

export const LOGIN_PATH = "/login"

let inFlightRefresh: Promise<boolean> | null = null

/**
 * Exchanges the refresh-token cookie for a new token pair. Concurrent callers
 * share one request: Django rotates the refresh token and blacklists the old one,
 * so two parallel refreshes would make the second one fail and log the user out.
 */
export function refreshSession(): Promise<boolean> {
  // Plain fetch, not apiClient: a refresh must never trigger the 401 interceptor.
  inFlightRefresh ??= fetch(`${API_CONFIG.baseURL}${ENDPOINTS.auth.refresh}`, {
    method: "POST",
    credentials: "include",
  })
    .then((res) => res.ok)
    .catch(() => false)
    .finally(() => {
      inFlightRefresh = null
    })

  return inFlightRefresh
}

export function redirectToLogin(): void {
  if (typeof window === "undefined") return

  const { pathname, search } = window.location
  if (pathname.startsWith(LOGIN_PATH)) return

  clearSessionMarker()
  const next = encodeURIComponent(pathname + search)
  window.location.href = `${LOGIN_PATH}?expired=1&next=${next}`
}

// "Stay signed in" marker. The real tokens are HttpOnly cookies the page cannot read, so this is only a note of the choice:
// localStorage = ticked (the server made a 30-day session), sessionStorage = not ticked (about 12 h, gone with the tab).
const MARKER_KEY = "comfort.session"

export function markSession(remember: boolean): void {
  try {
    clearSessionMarker()
    const stamp = JSON.stringify({ remember, at: Date.now() })
    ;(remember ? localStorage : sessionStorage).setItem(MARKER_KEY, stamp)
  } catch {
    // storage blocked (private mode): the cookies still work
  }
}

export function clearSessionMarker(): void {
  try {
    localStorage.removeItem(MARKER_KEY)
    sessionStorage.removeItem(MARKER_KEY)
  } catch {
    // ignore
  }
}
