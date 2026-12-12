import { useMemo, useState } from "react"
import { KeyRoundIcon } from "lucide-react"

import { DataTable, type DataTableColumn } from "@/components/data-table"
import { PageHeader } from "@/components/page-header"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { useGetStaffUsersQuery, type StaffUser } from "@/features/users/api"
import { SetPasswordDialog } from "../components/set-password-dialog"

const NO_USERS: StaffUser[] = []

/** Users & passwords: the owner sets or resets the password of any user. Owners only. */
export function UsersPasswordsPage() {
  const { data = NO_USERS, isLoading, error, refetch } = useGetStaffUsersQuery()
  const [target, setTarget] = useState<StaffUser | null>(null)

  const columns = useMemo<DataTableColumn<StaffUser>[]>(
    () => [
      {
        accessorKey: "full_name",
        header: "Name",
        cell: ({ row }) => (
          <div className="grid">
            <span className="font-medium">{row.original.full_name}</span>
            <span className="text-xs text-muted-foreground">{row.original.username || row.original.email}</span>
          </div>
        ),
      },
      {
        id: "roles",
        header: "Roles",
        // plain text so the search box can match role and branch names
        accessorFn: (u) => u.roles.map((r) => `${r.role_name} ${r.branch_name ?? "All branches"}`).join(" "),
        enableSorting: false,
        cell: ({ row }) => (
          <div className="flex flex-wrap gap-1">
            {row.original.roles.map((r) => (
              <Badge key={r.id} variant={r.branch ? "secondary" : "default"}>
                {r.role_name} · {r.branch_name ?? "All branches"}
              </Badge>
            ))}
          </div>
        ),
      },
      {
        accessorKey: "is_active",
        header: "Status",
        cell: ({ row }) =>
          row.original.is_active ? <Badge variant="secondary">Active</Badge> : <Badge variant="outline">Inactive</Badge>,
      },
      {
        id: "actions",
        header: () => <span className="sr-only">Actions</span>,
        enableSorting: false,
        cell: ({ row }) =>
          row.original.has_password ? (
            <div className="flex justify-end">
              <Button variant="outline" onClick={() => setTarget(row.original)}>
                <KeyRoundIcon data-icon="inline-start" />
                Set password
              </Button>
            </div>
          ) : (
            // an owner who signs in with Google only: no password to set
            <p className="text-right text-sm text-muted-foreground">Signs in with Google</p>
          ),
      },
    ],
    [],
  )

  return (
    <>
      <PageHeader
        title="Users & passwords"
        description="Set a new password for any user, for example when someone forgot theirs. They are logged out and log in with the new one."
      />

      <DataTable
        columns={columns}
        data={data}
        isLoading={isLoading}
        error={error}
        onRetry={refetch}
        getRowId={(u) => u.id}
        searchPlaceholder="Search name, email, role…"
        emptyTitle="No users yet"
        emptyMessage="Add users on the Users page first."
      />

      <SetPasswordDialog user={target} onClose={() => setTarget(null)} />
    </>
  )
}
