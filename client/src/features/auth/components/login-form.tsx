// shadcn "login-02" block form, wired to our auth. Components are used with their
// default Nova styles — no size/colour overrides.
import { useRef, useState } from "react"
import { useNavigate, useSearchParams } from "react-router"
import { AlertCircleIcon, EyeIcon, EyeOffIcon } from "lucide-react"
import { cn } from "cn"

import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Field, FieldDescription, FieldGroup, FieldLabel, FieldSet } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput } from "@/components/ui/input-group"
import { Spinner } from "@/components/ui/spinner"
import { getApiErrorMessage } from "@/lib/api/errors"
import { useAuth } from "@/lib/auth/use-auth"

/** Only allow redirects to paths inside this app (no //evil.com or https://…). */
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

export function LoginForm({ className, ...props }: React.ComponentProps<"form">) {
  const { login } = useAuth()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const expired = params.get("expired") === "1"

  const [email, setEmail] = useState("")
  const [password, setPassword] = useState("")
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState<string | null>(() => googleSignInError(params.get("google")))
  const [pending, setPending] = useState(false)

  // Set synchronously, so a double-click or repeated Enter can't start a second
  // login before React re-renders with pending=true.
  const inFlight = useRef(false)

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (inFlight.current) return

    if (!email.trim() || !password) {
      setError("Enter your email and password.")
      return
    }

    inFlight.current = true
    setError(null)
    setPending(true)
    try {
      await login({ email, password })
      // Keep the spinner until the page changes.
      navigate(safeNext(params.get("next")), { replace: true })
    } catch (err) {
      setError(getApiErrorMessage(err, "Couldn't log in. Check your connection and try again."))
      setPending(false)
    } finally {
      inFlight.current = false
    }
  }

  return (
    <form
      className={cn("flex flex-col gap-6", className)}
      onSubmit={handleSubmit}
      noValidate
      aria-busy={pending}
      {...props}
    >
      {/* disabled while logging in: no edits or second submit mid-request */}
      <FieldSet disabled={pending}>
        <FieldGroup>
          <h1 className="text-center text-2xl font-semibold">Log in</h1>

          {expired && !error && (
            <Alert>
              <AlertCircleIcon />
              <AlertDescription>Your session expired. Log in again to continue.</AlertDescription>
            </Alert>
          )}
          {error && (
            <Alert variant="destructive">
              <AlertCircleIcon />
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}

          <Field>
            <FieldLabel htmlFor="email">Email</FieldLabel>
            <Input
              id="email"
              size="lg"
              type="email"
              inputMode="email"
              autoComplete="username"
              autoFocus
              required
              placeholder="you@yourshop.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </Field>

          <Field>
            <FieldLabel htmlFor="password">Password</FieldLabel>
            <InputGroup size="lg">
              <InputGroupInput
                id="password"
                type={showPassword ? "text" : "password"}
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <InputGroupAddon align="inline-end">
                <InputGroupButton
                  size="icon-sm"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-pressed={showPassword}
                  onClick={() => setShowPassword((v) => !v)}
                >
                  {showPassword ? <EyeOffIcon /> : <EyeIcon />}
                </InputGroupButton>
              </InputGroupAddon>
            </InputGroup>
          </Field>

          <Field>
            <Button type="submit" size="xl">
              {pending && <Spinner data-icon="inline-start" />}
              Log in
            </Button>
            <FieldDescription className="text-center">Forgot your password? Contact your administrator.</FieldDescription>
          </Field>
        </FieldGroup>
      </FieldSet>
    </form>
  )
}
