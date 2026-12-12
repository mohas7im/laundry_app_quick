import { useMemo, useState } from "react"
import { PlusIcon } from "lucide-react"
import { toast } from "sonner"

import { ConfirmDialog } from "@/components/confirm-dialog"
import { DataTable, type DataTableColumn } from "@/components/data-table"
import { PageHeader } from "@/components/page-header"
import { RowActionButtons } from "@/components/row-action-buttons"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { getApiErrorMessage, getApiFieldErrors } from "@/lib/api/errors"
import { shopDateFormat } from "@/lib/format"
import { useAddOwnerEmailMutation, useGetOwnerEmailsQuery, useRemoveOwnerEmailMutation, type OwnerEmail } from "../api"

const NO_EMAILS: OwnerEmail[] = []

const addedOn = shopDateFormat({ day: "numeric", month: "short", year: "numeric" })

/** Owner access: the Google accounts that may sign in as owner. Owners only. */
export function OwnerAccessPage() {
  const { data = NO_EMAILS, isLoading, error, refetch } = useGetOwnerEmailsQuery()
  const [remove, { isLoading: removing }] = useRemoveOwnerEmailMutation()
  const [removingEntry, setRemovingEntry] = useState<OwnerEmail | null>(null)

  const columns = useMemo<DataTableColumn<OwnerEmail>[]>(
    () => [
      {
        accessorKey: "email",
        header: "Google account",
        cell: ({ row }) => (
          <span className="flex flex-wrap items-center gap-2 font-medium">
            {row.original.email}
            {row.original.is_you && <Badge variant="secondary">You</Badge>}
            {row.original.account_off && <Badge variant="outline">Account switched off</Badge>}
            {!row.original.enrolled && <Badge variant="outline">Not signed in yet</Badge>}
          </span>
        ),
      },
      {
        accessorKey: "added_by_name",
        header: "Added by",
        cell: ({ getValue }) => (getValue() as string | null) ?? "Server settings",
      },
      {
        accessorKey: "created_at",
        header: "Added on",
        sortFn: "datetime",
        cell: ({ getValue }) => addedOn.format(new Date(getValue() as string)),
      },
      {
        id: "actions",
        header: () => <span className="sr-only">Actions</span>,
        enableSorting: false,
        cell: ({ row }) => (
          <RowActionButtons
            label={row.original.email}
            onDelete={row.original.is_you ? undefined : () => setRemovingEntry(row.original)}
          />
        ),
      },
    ],
    [],
  )

  async function confirmRemove() {
    if (!removingEntry) return
    try {
      await remove(removingEntry.id).unwrap()
      toast.success("Removed from the owner list")
    } catch (err) {
      toast.error(getApiErrorMessage(err))
    } finally {
      setRemovingEntry(null)
    }
  }

  return (
    <>
      <PageHeader
        title="Owner access"
        description="Google accounts that can sign in as owner. An owner sees every branch, every report and every setting."
      />

      <AddEmailForm />

      <DataTable
        columns={columns}
        data={data}
        isLoading={isLoading}
        error={error}
        onRetry={refetch}
        getRowId={(entry) => entry.id}
        searchPlaceholder="Search email…"
        emptyTitle="No Google accounts yet"
        emptyMessage="Add the Google email of each person who should sign in as owner."
      />

      <ConfirmDialog
        open={!!removingEntry}
        onOpenChange={(open) => !open && setRemovingEntry(null)}
        title={`Remove ${removingEntry?.email}?`}
        description="This person is signed out and can no longer sign in with Google as owner. If Google was their only way in, their account is switched off; adding the email again later does not switch it back on (do that in Users)."
        confirmLabel="Remove"
        destructive
        pending={removing}
        onConfirm={confirmRemove}
      />
    </>
  )
}

function AddEmailForm() {
  const [add, { isLoading: adding }] = useAddOwnerEmailMutation()
  const [email, setEmail] = useState("")
  const [fieldError, setFieldError] = useState<string | null>(null)

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (adding) return
    if (!email.trim()) {
      setFieldError("Enter a Google email address.")
      return
    }
    setFieldError(null)
    try {
      const added = await add(email.trim()).unwrap()
      setEmail("")
      if (added.account_off) {
        toast.warning("Added, but this person's account is switched off. Switch it on in Users before they sign in.")
      } else {
        toast.success("Added to the owner list")
      }
    } catch (err) {
      const message = getApiFieldErrors(err).email
      if (message) setFieldError(message)
      else toast.error(getApiErrorMessage(err))
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="max-w-xl">
      <Field data-invalid={!!fieldError || undefined}>
        <FieldLabel htmlFor="owner-email">Add a Google account</FieldLabel>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Input
            id="owner-email"
            size="lg"
            type="email"
            inputMode="email"
            autoComplete="off"
            placeholder="name@gmail.com"
            value={email}
            aria-invalid={!!fieldError || undefined}
            onChange={(e) => setEmail(e.target.value)}
          />
          <Button type="submit" size="lg" disabled={adding}>
            {adding ? <Spinner data-icon="inline-start" /> : <PlusIcon data-icon="inline-start" />}
            Add
          </Button>
        </div>
        {fieldError ? (
          <FieldError>{fieldError}</FieldError>
        ) : (
          <FieldDescription>
            Only add people you trust with the whole business. They sign in with "Owner: Sign in with Google" on the
            login page. The first Google account that signs in with an email is the only one accepted for it.
          </FieldDescription>
        )}
      </Field>
    </form>
  )
}
