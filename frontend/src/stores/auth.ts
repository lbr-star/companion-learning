import { defineStore } from 'pinia'
import { ref } from 'vue'
import { authApi, type CurrentUser } from '../api/auth'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<CurrentUser | null>(null)
  const initialized = ref(false)

  async function restore() {
    if (initialized.value) return
    try {
      user.value = await authApi.me()
    } catch {
      user.value = null
    } finally {
      initialized.value = true
    }
  }

  async function login(username: string, password: string) {
    user.value = await authApi.login(username, password)
    initialized.value = true
  }

  async function logout() {
    await authApi.logout()
    user.value = null
    initialized.value = true
  }

  async function changePassword(currentPassword: string, newPassword: string) {
    user.value = await authApi.changePassword(currentPassword, newPassword)
  }

  return { user, initialized, restore, login, logout, changePassword }
})
