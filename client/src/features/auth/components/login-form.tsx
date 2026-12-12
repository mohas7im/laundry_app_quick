// Username + password form for the animated login page (styles in ../login.css).
import { useRef, useState } from "react"
import { useNavigate, useSearchParams } from "react-router"
import { AlertCircleIcon, ArrowRightIcon, EyeIcon, EyeOffIcon, LockIcon, UserIcon } from "lucide-react"

import { getApiErrorMessage } from "@/lib/api/errors"
import { useAuth } from "@/lib/auth/use-auth"

/** Only allow redirects to paths inside this app (no //evil.com or https://...). */
function safeNext(next: string | null): string {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/"
}

/** Plain words for /login?google=<reason>, where a refused Google sign-in lands (accounts/google_views.py). */
function googleSignInError(reason: string | null): string | null {
  switch (reason) {
    case null:
      return null
    case "not_allowed":
      return "This Google account is not on the owner list. Ask the owner to add it."
    case "unverified":
      return "Google has not verified this email address yet. Verify it with Google, then try again."
    case "other_google":
      return "This email is on the owner list for a different Google account. Ask the owner to remove it and add it again."
    case "not_authoritative":
      return "Google cannot confirm this address for a first sign-in. Use a Gmail address or an address of your own Google Workspace domain."
    case "account":
      return "This email belongs to a staff account, or to an account that is switched off. Ask the owner."
    default:
      return "Google sign-in did not finish. Please try again."
  }
}

export function LoginForm({ onForgot, ...props }: React.ComponentProps<"form"> & { onForgot?: () => void }) {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const expired = params.get("expired") === "1"

  const [username, setUsername] = useState("")
  const [password, setPassword] = useState("")
  const [showPassword, setShowPassword] = useState(false)
  // "Stay signed in": ticked = 30 days, not ticked = about 12 hours (the server decides from this flag)
  const [remember, setRemember] = useState(false)
  const [error, setError] = useState<string | null>(() => googleSignInError(params.get("google")))
  const [pending, setPending] = useState(false)

  // Set synchronously, so a double-click or repeated Enter can't start a second
  // login before React re-renders with pending=true.
  const inFlight = useRef(false)

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (inFlight.current) return

    if (!username.trim() || !password) {
      setError("Enter your username and your password.")
      return
    }

    inFlight.current = true
    setError(null)
    setPending(true)
    try {
      await login({ username, password, remember })
      // Keep the spinner until the page changes.
      navigate(safeNext(params.get("next")), { replace: true })
    } catch (err) {
      setError(getApiErrorMessage(err, "Couldn't sign in. Check your connection and try again."))
      setPending(false)
    } finally {
      inFlight.current = false
    }
  }

  return (
    <form className="lg-form" onSubmit={handleSubmit} noValidate aria-busy={pending} {...props}>
      {/* disabled while logging in: no edits or second submit mid-request */}
      <fieldset className="lg-fieldset" disabled={pending}>
        {expired && !error && (
          <div className="lg-alert lg-alert-info" role="status">
            <AlertCircleIcon aria-hidden="true" />
            <span>Your session expired. Sign in again to continue.</span>
          </div>
        )}
        {error && (
          <div className="lg-alert" role="alert">
            <AlertCircleIcon aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}

        <div className="lg-field">
          <label htmlFor="username">Username</label>
          <div className="lg-input-wrap">
            <UserIcon className="lg-icon" aria-hidden="true" />
            <input
              id="username"
              name="username"
              type="text"
              autoComplete="username"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              autoFocus
              required
              placeholder="e.g. comfort"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
            />
          </div>
        </div>

        <div className="lg-field">
          <label htmlFor="password">Password</label>
          <div className="lg-input-wrap">
            <LockIcon className="lg-icon" aria-hidden="true" />
            <input
              id="password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              required
              placeholder="Enter your password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <button
              type="button"
              className="lg-eye"
              aria-label={showPassword ? "Hide password" : "Show password"}
              aria-pressed={showPassword}
              onClick={() => setShowPassword((v) => !v)}
            >
              {showPassword ? <EyeOffIcon aria-hidden="true" /> : <EyeIcon aria-hidden="true" />}
            </button>
          </div>
        </div>

        <label className="lg-check">
          <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
          <span>Stay signed in</span>
        </label>

        <button type="submit" className="lg-submit">
          {pending ? <span className="lg-spinner" aria-hidden="true" /> : null}
          Sign in
          {!pending && <ArrowRightIcon aria-hidden="true" />}
        </button>
      </fieldset>
      {onForgot && (
        <button type="button" className="lg-link" onClick={onForgot}>
          Forgot your password?
        </button>
      )}
    </form>
  )
}
