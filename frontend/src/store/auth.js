import { create } from 'zustand'
import { persist } from 'zustand/middleware'

export const useAuthStore = create(
  persist(
    (set) => ({
      token: null,
      username: null,
      role: null,
      adminId: null,
      login: (token, username, role, adminId = null) =>
        set({ token, username, role, adminId: adminId ?? null }),
      logout: () => set({ token: null, username: null, role: null, adminId: null }),
    }),
    { name: 'auth' }
  )
)
