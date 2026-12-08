import {
  createContext,
  startTransition,
  useCallback,
  useContext,
  useMemo,
  useSyncExternalStore,
} from 'react'

export const LOCATION_EVENT = 'medical-collab-popstate'
export const BASE_PATH = '/medcollab'

const RouterContext = createContext(null)

let cachedLocationSnapshot = null

export function normalizePath(pathname) {
  if (!pathname || pathname === '/') {
    return '/'
  }

  let normalized = pathname.endsWith('/') && pathname.length > 1
    ? pathname.slice(0, -1)
    : pathname

  if (normalized.startsWith(BASE_PATH)) {
    normalized = normalized.slice(BASE_PATH.length) || '/'
  }

  return normalized || '/'
}

function getLocationSnapshot() {
  const nextSnapshot = {
    pathname: normalizePath(window.location.pathname),
    search: window.location.search,
    hash: window.location.hash,
  }

  if (
    cachedLocationSnapshot
    && cachedLocationSnapshot.pathname === nextSnapshot.pathname
    && cachedLocationSnapshot.search === nextSnapshot.search
    && cachedLocationSnapshot.hash === nextSnapshot.hash
  ) {
    return cachedLocationSnapshot
  }

  cachedLocationSnapshot = nextSnapshot
  return cachedLocationSnapshot
}

function subscribeLocation(listener) {
  const handleChange = () => listener()

  window.addEventListener('popstate', handleChange)
  window.addEventListener(LOCATION_EVENT, handleChange)

  return () => {
    window.removeEventListener('popstate', handleChange)
    window.removeEventListener(LOCATION_EVENT, handleChange)
  }
}

export function RouterProvider({ children }) {
  const location = useSyncExternalStore(
    subscribeLocation,
    getLocationSnapshot,
    getLocationSnapshot,
  )

  const navigate = useCallback((to, options = {}) => {
    const nextUrl = new URL(to, window.location.origin)
    let nextPath = `${nextUrl.pathname}${nextUrl.search}${nextUrl.hash}`

    if (!to.includes('://') && !nextUrl.pathname.startsWith(BASE_PATH)) {
      nextPath = `${BASE_PATH}${nextUrl.pathname === '/' ? '' : nextUrl.pathname}${nextUrl.search}${nextUrl.hash}`
    }

    const currentPath = `${window.location.pathname}${window.location.search}${window.location.hash}`

    if (nextPath === currentPath) {
      return
    }

    startTransition(() => {
      if (options.replace) {
        window.history.replaceState({}, '', nextPath)
      } else {
        window.history.pushState({}, '', nextPath)
      }
      window.dispatchEvent(new Event(LOCATION_EVENT))
    })
  }, [])

  const goBack = useCallback(() => {
    window.history.back()
  }, [])

  const contextValue = useMemo(
    () => ({ location, navigate, goBack }),
    [location, navigate, goBack],
  )

  return (
    <RouterContext.Provider value={contextValue}>
      {children}
    </RouterContext.Provider>
  )
}

export function useRouter() {
  const context = useContext(RouterContext)

  if (!context) {
    throw new Error('Router context is unavailable.')
  }

  return context
}
