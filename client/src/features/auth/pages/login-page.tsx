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
  const [forgot, setForgot] = useState(false)

  return (
    <div className="lg-root">
      <main className="lg-card">
        <section className="lg-visual" aria-label={`${APP_NAME} introduction`}>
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
          <header className="lg-heading">
            <img className="lg-logo" src="/comfort-logo.png" alt={APP_NAME} />
            <div className="lg-tag">Staff portal</div>
            <h1 className="lg-title">{forgot ? "Forgot password" : "Welcome back."}</h1>
            <p className="lg-sub">
              {forgot
                ? "Reset your password with a code from the shop owner."
                : "Sign in with the account provided by your shop owner."}
            </p>
          </header>
          {forgot ? (
            <ForgotPasswordForm onBack={() => setForgot(false)} />
          ) : (
            <>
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
