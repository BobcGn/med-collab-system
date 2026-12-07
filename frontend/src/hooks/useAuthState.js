import { useSyncExternalStore } from 'react'
import { authStore } from '../lib/auth'

let cachedAuthSnapshot = null

function getAuthSnapshot() {
  const rawUser = window.localStorage.getItem('currentUser')
  const token = window.localStorage.getItem('token')

  if (
    cachedAuthSnapshot
    && cachedAuthSnapshot.rawUser === rawUser
    && cachedAuthSnapshot.token === token
  ) {
    return cachedAuthSnapshot.value
  }

  let user = null
  if (rawUser) {
    try {
      user = JSON.parse(rawUser)
    } catch (_error) {
      user = null
    }
  }

  cachedAuthSnapshot = {
    rawUser,
    token,
    value: {
      user,
      token,
      isAuthenticated: Boolean(token),
    },
  }

  return cachedAuthSnapshot.value
}

function subscribeAuth(listener) {
  return authStore.subscribe(listener)
}

export function useAuthState() {
  return useSyncExternalStore(subscribeAuth, getAuthSnapshot, getAuthSnapshot)
}
