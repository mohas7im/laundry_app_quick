import { baseApi } from "@/lib/api/base-api"
import { ENDPOINTS } from "@/lib/api/endpoints"

// Mirrors accounts.serializers.OwnerGoogleEmailSerializer
/** A Google account that may sign in as owner. */
export interface OwnerEmail {
  id: string
  email: string
  /** null = it came from the server settings, not from a person. */
  added_by_name: string | null
  created_at: string
  /** The account you are signed in with: it can't be removed by you. */
  is_you: boolean
  /**
   * The user with this email is switched off, so Google sign-in is refused for now.
   * Being on the list never switches an account on: an owner does that on the Users page.
   */
  account_off: boolean
  /**
   * Someone has signed in with this email. From then on only that Google account is accepted
   * for it; removing the email and adding it again starts fresh.
   */
  enrolled: boolean
}

export const ownerApi = baseApi.injectEndpoints({
  endpoints: (build) => ({
    getOwnerEmails: build.query<OwnerEmail[], void>({
      query: () => ENDPOINTS.owner.googleEmails.list,
      providesTags: ["OwnerEmail"],
    }),
    addOwnerEmail: build.mutation<OwnerEmail, string>({
      query: (email) => ({ url: ENDPOINTS.owner.googleEmails.list, method: "POST", data: { email } }),
      // adding or removing can switch an owner account on or off, which the Users page shows
      invalidatesTags: ["OwnerEmail", "User"],
    }),
    removeOwnerEmail: build.mutation<void, string>({
      query: (id) => ({ url: ENDPOINTS.owner.googleEmails.byId(id), method: "DELETE" }),
      invalidatesTags: ["OwnerEmail", "User"],
    }),
    /** Sets a user's password. Nothing comes back, and nothing is cached: the password is sent once. */
    setUserPassword: build.mutation<void, { id: string; newPassword: string }>({
      query: ({ id, newPassword }) => ({
        url: ENDPOINTS.owner.setPassword(id),
        method: "POST",
        data: { new_password: newPassword },
      }),
    }),
  }),
})

export const {
  useGetOwnerEmailsQuery,
  useAddOwnerEmailMutation,
  useRemoveOwnerEmailMutation,
  useSetUserPasswordMutation,
} = ownerApi
