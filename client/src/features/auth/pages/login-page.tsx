import { useState } from "react"

import { APP_NAME } from "@/config/navigation"
import { GoogleOwnerButton } from "../components/google-owner-button"
import { LoginArt } from "../components/login-art"
import { ForgotPasswordForm } from "../components/forgot-password-form"
import { LoginForm } from "../components/login-form"
import "../login.css"

/**
 * Split-screen staff login: animated brand panel (a short banner on phones) and the form.
 * Always fits one screen (100dvh); the only scroll is a safety net for tiny landscape /
 * keyboard-open viewports.
 */
export function LoginPage() {
  const [paused, setPaused] = useState(false)
  const [forgot, setForgot] = useState(false)

  return (
    <div className="lg-root" data-paused={paused}>
      <main className="lg-card">
        <section className="lg-visual" aria-label={`${APP_NAME} introduction`}>
          <div className="lg-eyebrow">
            <span className="lg-dot" aria-hidden="true" /> COMFORT+ / STAFF PORTAL
          </div>
          <button
            type="button"
            className="lg-motion"
            aria-pressed={paused}
            onClick={() => setPaused((p) => !p)}
          >
            {paused ? "Play motion" : "Pause motion"}
          </button>
          <LoginArt />
          <div className="lg-copy">
            <h2>
              Fresh starts.
              <br />
              Smarter laundry.
            </h2>
            <p>Your everyday workspace for managing laundry operations.</p>
          </div>
        </section>

        <section className="lg-panel">
          <img className="lg-logo" src="/comfort-logo.png" alt={APP_NAME} />
          <div className="lg-tag">Staff portal</div>
          <h1 className="lg-title">{forgot ? "Forgot password" : "Welcome back."}</h1>
          {forgot ? (
            <>
              <p className="lg-sub">Reset your password with a code from the shop owner.</p>
              <ForgotPasswordForm onBack={() => setForgot(false)} />
            </>
          ) : (
            <>
              <p className="lg-sub">Sign in with the account provided by your shop owner.</p>
              <LoginForm onForgot={() => setForgot(true)} />
              {/* only when the server has Google sign-in switched on */}
              <GoogleOwnerButton />
            </>
          )}
        </section>
      </main>
    </div>
  )
}
