import { NavLink, useLocation } from "react-router"
import { KeyRoundIcon, LayoutDashboardIcon, ShieldCheckIcon, type LucideIcon } from "lucide-react"

import {
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
} from "@/components/ui/sidebar"
import { useAuth } from "@/lib/auth/use-auth"

/**
 * The owner's own pages. Fixed here, not in the menus table: a database menu can be given
 * to any role on the Permissions page, and these pages must stay with the owner.
 * The API checks the Owner role again on every call.
 */
const OWNER_PAGES: { name: string; link: string; icon: LucideIcon }[] = [
  { name: "Owner dashboard", link: "/owner/dashboard", icon: LayoutDashboardIcon },
  { name: "Owner access", link: "/owner/access", icon: ShieldCheckIcon },
  { name: "Users & passwords", link: "/owner/users", icon: KeyRoundIcon },
]

export function NavOwner() {
  const { user } = useAuth()
  const { pathname } = useLocation()
  if (!user?.is_owner) return null

  return (
    <SidebarGroup>
      <SidebarGroupLabel>Owner</SidebarGroupLabel>
      <SidebarGroupContent>
        <SidebarMenu>
          {OWNER_PAGES.map((page) => (
            <SidebarMenuItem key={page.link}>
              <SidebarMenuButton tooltip={page.name} isActive={pathname === page.link} render={<NavLink to={page.link} />}>
                <page.icon />
                <span>{page.name}</span>
              </SidebarMenuButton>
            </SidebarMenuItem>
          ))}
        </SidebarMenu>
      </SidebarGroupContent>
    </SidebarGroup>
  )
}
