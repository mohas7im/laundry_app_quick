import { apiClient } from "@/lib/api/client"
import { ENDPOINTS } from "@/lib/api/endpoints"
import { getLastBranchId } from "./active-branch"
import { clearSessionMarker, markSession } from "./session"

export interface LoginCredentials {
  /** Email, or the part before the @ (the username). */
  username: string
  password: string
  /** "Stay signed in": a 30-day session kept by the browser, instead of about 12 hours. */
  remember: boolean
}

/** A branch the user can work in, with the roles and permissions that apply there. */
export interface UserBranch {
  id: string
  name: string
  code: string
  /** Organization-wide roles plus roles given for this branch. */
  roles: { id: string; name: string }[]
  permissions: string[]
}

// Mirrors accounts.serializers.MeSerializer
export interface AuthUser {
  id: string
  email: string
  full_name: string
  phone: string
  is_owner: boolean
  /** Organization-wide roles and their permissions (apply in every branch). */
  roles: string[]
  permissions: string[]
  /** The branch in the current access token. */
  active_branch_id: string | null
  /** Every branch the user may switch to. */
  branches: UserBranch[]
  /** False for an owner who has not verified their email yet: owner pages stay closed. */
  profile_complete: boolean
  verified_email: string
  date_joined: string
  last_login: string | null
}

export interface ChangePasswordPayload {
  current_password: string
  new_password: string
}

// ── In-memory cache ──────────────────────────────────────────────────────
let cachedUser: AuthUser | null = null
let inFlightMeRequest: Promise<AuthUser | null> | null = null

export const authService = {
  /** Logs in; Django sets the HttpOnly cookies (15m access + a 30-day or 12-hour refresh). */
  async login(credentials: LoginCredentials): Promise<AuthUser> {
    const { data } = await apiClient.post<{ data: AuthUser }>(ENDPOINTS.auth.login, {
      username: credentials.username.trim().toLowerCase(),
      password: credentials.password,
      remember_me: credentials.remember, // the server sets how long the session lasts
      branch_id: getLastBranchId(), // land in the last-used branch if still allowed
    })
    cachedUser = data.data
    markSession(credentials.remember)
    return data.data
  },

  /** Re-issues the tokens scoped to another branch (new role/permission claims). */
  async switchBranch(branchId: string): Promise<AuthUser> {
    const { data } = await apiClient.post<{ data: AuthUser }>(ENDPOINTS.auth.switchBranch, {
      branch_id: branchId,
    })
    cachedUser = data.data
    return data.data
  },

  /** Blacklists the refresh token, clears the cookies and the cached user. */
  async logout(): Promise<void> {
    try {
      await apiClient.post(ENDPOINTS.auth.logout)
    } finally {
      cachedUser = null
      inFlightMeRequest = null
      clearSessionMarker()
    }
  },

  /** True when this server has owner sign-in with Google switched on. Any failure counts as off. */
  async googleSignInEnabled(): Promise<boolean> {
    try {
      const { data } = await apiClient.get<{ data: { enabled: boolean } }>(ENDPOINTS.auth.google, {
        skipAuthRedirect: true,
      })
      return data.data.enabled === true
    } catch {
      return false
    }
  },

  /** Changes the password. Django logs out other devices and re-issues cookies. */
  async changePassword(payload: ChangePasswordPayload): Promise<void> {
    await apiClient.post(ENDPOINTS.auth.changePassword, payload)
  },

  /** The logged-in user, or null. Cached; concurrent callers share one request. */
  async me(forceRefresh = false): Promise<AuthUser | null> {
    if (cachedUser && !forceRefresh) return cachedUser
    if (inFlightMeRequest && !forceRefresh) return inFlightMeRequest

    inFlightMeRequest = (async () => {
      try {
        // On app start a 401 just means "not logged in" — the route guard redirects.
        const { data } = await apiClient.get<{ data: AuthUser | null }>(ENDPOINTS.auth.me, { skipAuthRedirect: true })
        cachedUser = data.data
        return data.data
      } catch {
        cachedUser = null
        return null
      } finally {
        inFlightMeRequest = null
      }
    })()

    return inFlightMeRequest
  },
}

/** Forgot password step 1: the code goes to the owner's email. The answer is always the same. */
export async function requestPasswordReset(username: string): Promise<void> {
  await apiClient.post(ENDPOINTS.auth.forgotPassword, { username: username.trim() }, { skipAuthRedirect: true })
}

/** Forgot password step 2: the code the owner gave + a new password. */
export async function confirmPasswordReset(payload: { username: string; code: string; newPassword: string }): Promise<void> {
  await apiClient.post(
    ENDPOINTS.auth.forgotPasswordConfirm,
    { username: payload.username.trim(), code: payload.code.trim(), new_password: payload.newPassword },
    { skipAuthRedirect: true },
  )
}

export interface OwnerEmailStatus {
  verified_email: string
  email_verified_at: string | null
  /** First address of OWNER_GOOGLE_EMAILS: pre-fills the field. */
  suggested_email: string
}

export async function getOwnerEmailStatus(): Promise<OwnerEmailStatus> {
  const { data } = await apiClient.get<{ data: OwnerEmailStatus }>(ENDPOINTS.auth.ownerEmail)
  return data.data
}

export async function sendOwnerEmailCode(email: string): Promise<void> {
  await apiClient.post(ENDPOINTS.auth.ownerEmailSendCode, { email: email.trim() })
}

/** A right code: returns the updated user (profile_complete = true). */
export async function verifyOwnerEmail(code: string): Promise<AuthUser> {
  const { data } = await apiClient.post<{ data: AuthUser }>(ENDPOINTS.auth.ownerEmailVerify, { code: code.trim() })
  return data.data
}
