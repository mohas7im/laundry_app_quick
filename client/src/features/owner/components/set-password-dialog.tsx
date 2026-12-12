import { useState } from "react"
import { EyeIcon, EyeOffIcon } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { getApiErrorMessage, getApiFieldErrors } from "@/lib/api/errors"
import type { StaffUser } from "@/features/users/api"
import { useSetUserPasswordMutation } from "../api"

type Props = {
  /** The user who gets the new password; null = closed. */
  user: StaffUser | null
  onClose: () => void
}

/** The owner types a new password for one user. It is sent once and never shown again. */
export function SetPasswordDialog({ user, onClose }: Props) {
  return (
    <Dialog open={!!user} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        {user && <SetPasswordForm key={user.id} user={user} onDone={onClose} />}
      </DialogContent>
    </Dialog>
  )
}

function SetPasswordForm({ user, onDone }: { user: StaffUser; onDone: () => void }) {
  const [setPassword, { isLoading: saving, reset }] = useSetUserPasswordMutation()
  const [password, setPasswordValue] = useState("")
  const [repeat, setRepeat] = useState("")
  const [show, setShow] = useState(false)
  const [errors, setErrors] = useState<{ password?: string; repeat?: string }>({})

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (saving) return
    if (!password) return setErrors({ password: "Enter the new password." })
    if (password !== repeat) return setErrors({ repeat: "The two passwords are not the same." })
    setErrors({})
    try {
      await setPassword({ id: user.id, newPassword: password }).unwrap()
      toast.success(`Password set. ${user.full_name} must log in again.`)
      onDone()
    } catch (err) {
      const message = getApiFieldErrors(err).new_password
      if (message) setErrors({ password: message })
      else toast.error(getApiErrorMessage(err))
    } finally {
      reset() // drop the request (and the password in it) from the app's memory
    }
  }

  const type = show ? "text" : "password"

  return (
    <form onSubmit={handleSubmit} noValidate>
      <FieldGroup>
        <DialogHeader>
          <DialogTitle>Set password for {user.full_name}</DialogTitle>
          <DialogDescription>
            {user.email}. They are logged out everywhere and log in with the new password. Tell them the password in
            person; it is not shown again.
          </DialogDescription>
        </DialogHeader>

        <Field data-invalid={!!errors.password || undefined}>
          <FieldLabel htmlFor="new-password">New password</FieldLabel>
          <Input
            id="new-password"
            size="lg"
            type={type}
            autoComplete="new-password"
            autoFocus
            value={password}
            aria-invalid={!!errors.password || undefined}
            onChange={(e) => setPasswordValue(e.target.value)}
          />
          {errors.password ? (
            <FieldError>{errors.password}</FieldError>
          ) : (
            <FieldDescription>At least 8 characters, not only numbers, not a common password.</FieldDescription>
          )}
        </Field>
        <Field data-invalid={!!errors.repeat || undefined}>
          <FieldLabel htmlFor="repeat-password">Type it again</FieldLabel>
          <Input
            id="repeat-password"
            size="lg"
            type={type}
            autoComplete="new-password"
            value={repeat}
            aria-invalid={!!errors.repeat || undefined}
            onChange={(e) => setRepeat(e.target.value)}
          />
          {errors.repeat && <FieldError>{errors.repeat}</FieldError>}
        </Field>

        <DialogFooter className="sm:justify-between">
          <Button type="button" variant="ghost" onClick={() => setShow((v) => !v)} aria-pressed={show}>
            {show ? <EyeOffIcon data-icon="inline-start" /> : <EyeIcon data-icon="inline-start" />}
            {show ? "Hide" : "Show"}
          </Button>
          <div className="flex gap-2">
            <Button type="button" variant="outline" onClick={onDone}>
              Cancel
            </Button>
            <Button type="submit" disabled={saving}>
              {saving && <Spinner data-icon="inline-start" />}
              Set password
            </Button>
          </div>
        </DialogFooter>
      </FieldGroup>
    </form>
  )
}
