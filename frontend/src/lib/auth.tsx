import { useQuery, useQueryClient } from "@tanstack/react-query"
import { createContext, useContext, useEffect, type ReactNode } from "react"
import { api, ApiError } from "../api/client"

export type Me = {
  id: string
  username: string
  display_name: string
  display_name_ar: string | null
  roles: string[]
  permissions: string[]
  branch_code: string | null
  locale: string
  tenant: { id: string; code: string; name: string; name_ar: string | null; is_synthetic: boolean; is_platform: boolean }
  mfa_enabled: boolean
  mfa_passed: boolean
  mfa_setup_required: boolean
  must_change_password: boolean
}

type Ctx = { me: Me | null; loading: boolean; can: (p: string) => boolean; refresh: () => Promise<unknown> }
const AuthCtx = createContext<Ctx>({ me: null, loading: true, can: () => false, refresh: async () => {} })

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const q = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        return await api<Me>("/auth/me")
      } catch (e) {
        if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return null
        throw e
      }
    },
    staleTime: 60_000,
    retry: false,
  })
  useEffect(() => {
    const h = () => { qc.setQueryData(["me"], null) }
    window.addEventListener("rasd:unauthenticated", h)
    return () => window.removeEventListener("rasd:unauthenticated", h)
  }, [qc])
  const me = q.data ?? null
  const value: Ctx = {
    me,
    loading: q.isLoading,
    can: (p) => !!me?.permissions.includes(p),
    refresh: () => qc.invalidateQueries({ queryKey: ["me"] }),
  }
  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>
}

export function useAuth() {
  return useContext(AuthCtx)
}

/** Fully signed in: password changed, MFA set up where required, second factor passed. */
export function isReady(me: Me | null): boolean {
  return !!me && me.mfa_passed && !me.mfa_setup_required && !me.must_change_password
}
