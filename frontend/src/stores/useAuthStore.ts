import { create } from 'zustand'
import { devtools, persist } from 'zustand/middleware'
import { getToken, removeToken, setToken } from '@/utils/auth.ts'

type UserInfo = {
  userId?: number | string
  username: string
  displayName: string
  avatar?: string
}

let sessionScopeCounter = 0

type AuthState = {
  sessionScope: string
  token: string
  userInfo: UserInfo | null
  isAuthenticated: boolean
  setLoginState: (token: string, userInfo?: UserInfo | null) => void
  logout: () => void
  syncFromCookie: () => void
}

function cookieToken(): string {
  return getToken() ?? ''
}

export const useAuthStore = create<AuthState>()(
  devtools(
    persist(
      (set) => ({
        sessionScope: String(sessionScopeCounter),
        token: cookieToken(),
        userInfo: null,
        isAuthenticated: Boolean(cookieToken()),

        setLoginState: (token, userInfo) => {
          setToken(token)
          set({
            sessionScope: String(++sessionScopeCounter),
            token,
            userInfo: userInfo ?? null,
            isAuthenticated: true,
          })
        },

        logout: () => {
          removeToken()
          set({
            sessionScope: String(++sessionScopeCounter),
            token: '',
            userInfo: null,
            isAuthenticated: false,
          })
        },

        syncFromCookie: () => {
          const token = cookieToken()
          set((state) => ({
            sessionScope:
              state.token === token ? state.sessionScope : String(++sessionScopeCounter),
            token,
            isAuthenticated: Boolean(token),
          }))
        },
      }),
      {
        name: 'media-forge-auth',
        partialize: (state) => ({
          token: state.token,
          isAuthenticated: state.isAuthenticated,
        }),
        onRehydrateStorage: () => (state) => {
          state?.syncFromCookie()
        },
      },
    ),
  ),
)

/** Check if user is logged in — token from cookie must exist AND state must agree. */
export function isLoggedIn(): boolean {
  const cookie = getToken()
  const { token, isAuthenticated } = useAuthStore.getState()
  return Boolean(cookie) && Boolean(token) && isAuthenticated
}
