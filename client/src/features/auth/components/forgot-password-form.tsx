// Forgot password, open to everyone. Step 1: say who you are, a 6-digit code goes to the OWNER's
// email. Step 2: type the code the owner gives you and a new password. Styles in ../login.css.
import { useRef, useState } from "react"
import { AlertCircleIcon, ArrowLeftIcon, CheckCircle2Icon, EyeIcon, EyeOffIcon, KeyRoundIcon, LockIcon, UserIcon } from "lucide-react"

import { getApiErrorMessage } from "@/lib/api/errors"
import { confirmPasswordReset, requestPasswordReset } from "@/lib/auth/auth.api"

type Step = "ask" | "code" | "done"

export function ForgotPasswordForm({ onBack }: { onBack: () => void }) {
  const [step, setStep] = useState<Step>("ask")
  const [username, setUsername] = useState("")
  const [code, setCode] = useState("")
  const [password, setPassword] = useState("")
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [pending, setPending] = useState(false)
  const inFlight = useRef(false)

  async function run(action: () => Promise<void>, fallback: string) {
    if (inFlight.current) return
    inFlight.current = true
    setError(null)
    setPending(true)
    try {
      await action()
    } catch (err) {
      setError(getApiErrorMessage(err, fallback))
    } finally {
      inFlight.current = false
      setPending(false)
    }
  }

  function ask(e: React.FormEvent) {
    e.preventDefault()
    if (!username.trim()) {
      setError("Enter your username.")
      return
    }
    void run(async () => {
      await requestPasswordReset(username)
      setStep("code") // the same answer whether or not the account exists
    }, "Couldn't send the request. Try again.")
  }

  function confirm(e: React.FormEvent) {
    e.preventDefault()
    if (!/^\d{6}$/.test(code.trim()) || !password) {
      setError("Enter the 6-digit code and a new password.")
      return
    }
    void run(async () => {
      await confirmPasswordReset({ username, code, newPassword: password })
      setPassword("")
      setStep("done")
    }, "Couldn't change the password. Try again.")
  }

  return (
    <div className="lg-forgot">
      <button type="button" className="lg-link lg-back" onClick={onBack}>
        <ArrowLeftIcon aria-hidden="true" /> Back to sign in
      </button>

      {error && (
        <div className="lg-alert" role="alert">
          <AlertCircleIcon aria-hidden="true" />
          <span>{error}</span>
        </div>
      )}

      {step === "ask" && (
        <form className="lg-form" onSubmit={ask} noValidate aria-busy={pending}>
          <fieldset className="lg-fieldset" disabled={pending}>
            <p className="lg-note">
              Enter your username. A 6-digit code is sent to the shop owner, who gives it to you if they approve.
            </p>
            <div className="lg-field">
              <label htmlFor="fp-username">Username</label>
              <div className="lg-input-wrap">
                <UserIcon className="lg-icon" aria-hidden="true" />
                <input
                  id="fp-username"
                  name="username"
                  type="text"
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  autoFocus
                  required
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                />
              </div>
            </div>
            <button type="submit" className="lg-submit">
              {pending ? <span className="lg-spinner" aria-hidden="true" /> : null}
              Send code to the owner
            </button>
            <button type="button" className="lg-link" onClick={() => setStep("code")}>
              I already have a code
            </button>
          </fieldset>
        </form>
      )}

      {step === "code" && (
        <form className="lg-form" onSubmit={confirm} noValidate aria-busy={pending}>
          <fieldset className="lg-fieldset" disabled={pending}>
            <p className="lg-note">
              If the account exists, a code was sent to the owner. Ask the owner for it. It works once and expires in 10 minutes.
            </p>
            {!username.trim() && (
              <div className="lg-field">
                <label htmlFor="fp-username2">Username</label>
                <div className="lg-input-wrap">
                  <UserIcon className="lg-icon" aria-hidden="true" />
                  <input
                    id="fp-username2"
                    name="username"
                    type="text"
                    autoComplete="username"
                    autoCapitalize="none"
                    spellCheck={false}
                    required
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                  />
                </div>
              </div>
            )}
            <div className="lg-field">
              <label htmlFor="fp-code">6-digit code</label>
              <div className="lg-input-wrap">
                <KeyRoundIcon className="lg-icon" aria-hidden="true" />
                <input
                  id="fp-code"
                  name="code"
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={6}
                  autoFocus
                  required
                  value={code}
                  onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
                />
              </div>
            </div>
            <div className="lg-field">
              <label htmlFor="fp-password">New password</label>
              <div className="lg-input-wrap">
                <LockIcon className="lg-icon" aria-hidden="true" />
                <input
                  id="fp-password"
                  name="new-password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  required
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
            <button type="submit" className="lg-submit">
              {pending ? <span className="lg-spinner" aria-hidden="true" /> : null}
              Change password
            </button>
          </fieldset>
        </form>
      )}

      {step === "done" && (
        <div className="lg-alert lg-alert-ok" role="status">
          <CheckCircle2Icon aria-hidden="true" />
          <span>Password changed. Sign in with your new password.</span>
        </div>
      )}
    </div>
  )
}
