import { useEffect, useState } from "react"
import { MailCheckIcon } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Spinner } from "@/components/ui/spinner"
import { getApiErrorMessage } from "@/lib/api/errors"
import { getOwnerEmailStatus, sendOwnerEmailCode, verifyOwnerEmail } from "@/lib/auth/auth.api"
import { useAuth } from "@/lib/auth/use-auth"

/**
 * The owner proves they read their email: type the address (pre-filled from the server list),
 * get a 6-digit code, type it back. Until then owner-only pages are closed ("profile not complete").
 */
export function OwnerEmailVerify() {
  const { reload } = useAuth()
  const [email, setEmail] = useState("")
  const [code, setCode] = useState("")
  const [sent, setSent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let current = true
    getOwnerEmailStatus()
      .then((s) => current && setEmail((old) => old || s.verified_email || s.suggested_email))
      .catch(() => undefined) // the field just stays empty
    return () => {
      current = false
    }
  }, [])

  async function send() {
    if (!email.trim()) {
      setError("Enter your Gmail address.")
      return
    }
    setBusy(true)
    setError(null)
    try {
      await sendOwnerEmailCode(email)
      setSent(true)
      toast.success(`A code was sent to ${email.trim()}.`)
    } catch (err) {
      setError(getApiErrorMessage(err, "Couldn't send the code. Try again."))
    } finally {
      setBusy(false)
    }
  }

  async function verify() {
    if (!/^\d{6}$/.test(code.trim())) {
      setError("Enter the 6-digit code from the email.")
      return
    }
    setBusy(true)
    setError(null)
    try {
      await verifyOwnerEmail(code)
      toast.success("Email verified.")
      await reload() // profile_complete turns true: the owner pages open
    } catch (err) {
      setError(getApiErrorMessage(err, "Couldn't verify the code. Try again."))
      setBusy(false)
    }
  }

  return (
    <div className="grid gap-4">
      <div className="grid gap-2">
        <Label htmlFor="owner-email">Gmail address</Label>
        <Input
          id="owner-email"
          type="email"
          autoComplete="email"
          value={email}
          disabled={busy}
          onChange={(e) => setEmail(e.target.value)}
        />
        <Button type="button" variant={sent ? "outline" : "default"} onClick={() => void send()} disabled={busy}>
          {busy && !sent ? <Spinner /> : null}
          {sent ? "Send a new code" : "Send code"}
        </Button>
      </div>

      {sent && (
        <div className="grid gap-2">
          <Label htmlFor="owner-email-code">6-digit code</Label>
          <Input
            id="owner-email-code"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            value={code}
            disabled={busy}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
          />
          <Button type="button" onClick={() => void verify()} disabled={busy}>
            {busy ? <Spinner /> : null}
            Verify email
          </Button>
        </div>
      )}

      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
    </div>
  )
}

/** Shown in place of an owner page while the profile is incomplete. */
export function ProfileIncomplete() {
  return (
    <div className="mx-auto grid w-full max-w-md gap-4 py-8">
      <div className="grid gap-1">
        <h1 className="flex items-center gap-2 text-xl font-semibold">
          <MailCheckIcon className="size-5" aria-hidden="true" />
          Your profile is not complete
        </h1>
        <p className="text-sm text-muted-foreground">
          Verify your email to open the owner pages (Owner access, Users &amp; passwords, reports).
        </p>
      </div>
      <OwnerEmailVerify />
    </div>
  )
}

/** A bar at the top of every page for an owner whose profile is not complete, with a button that opens the form. */
export function ProfileIncompleteBanner() {
  const { user } = useAuth()
  const [open, setOpen] = useState(false)
  if (!user?.is_owner || user.profile_complete) return null

  return (
    <>
      <div
        role="status"
        className="flex flex-wrap items-center justify-between gap-2 border-b bg-amber-50 px-4 py-2 text-sm text-amber-900"
      >
        <span>Your profile is not complete — verify your email.</span>
        <Button size="sm" onClick={() => setOpen(true)}>
          Verify email
        </Button>
      </div>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Your profile is not complete</DialogTitle>
            <DialogDescription>Verify your email to open the owner pages.</DialogDescription>
          </DialogHeader>
          <OwnerEmailVerify />
        </DialogContent>
      </Dialog>
    </>
  )
}
