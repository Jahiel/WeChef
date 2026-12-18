import {
  addTransitionType,
  createContext,
  startTransition,
  use,
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ComponentProps,
  type MouseEvent,
  type ReactNode,
} from 'react'

/** Direction of a navigation; the page transitions pick their animation from it. */
export type NavType = 'nav-forward' | 'nav-back' | 'nav-same'

interface Location {
  path: string
  query: string // without the leading "?"
}

interface RouterValue extends Location {
  navigate: (to: string, type?: NavType) => void
}

const RECIPE_PATH = /^\/recipes\/([0-9]{1,25})$/

export function matchRecipe(path: string): string | null {
  return RECIPE_PATH.exec(path)?.[1] ?? null
}

function read(): Location {
  return { path: window.location.pathname, query: window.location.search.slice(1) }
}

const RouterContext = createContext<RouterValue>({ path: '/', query: '', navigate: () => {} })

/** Location as React state (not an external store) so navigations run as transitions. */
export function Router({ children }: { children: ReactNode }) {
  const [location, setLocation] = useState(read)
  const go = useCallback((next: Location, type: NavType) => {
    startTransition(() => {
      addTransitionType(type)
      setLocation(next)
    })
  }, [])
  useEffect(() => {
    const onPop = () => go(read(), 'nav-back')
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [go])
  const navigate = useCallback(
    (to: string, type: NavType = 'nav-same') => {
      window.history.replaceState({ scrollY: window.scrollY }, '')
      window.history.pushState(null, '', to)
      go(read(), type)
    },
    [go],
  )
  const value = useMemo(() => ({ ...location, navigate }), [location, navigate])
  return <RouterContext value={value}>{children}</RouterContext>
}

export function useRouter(): RouterValue {
  return use(RouterContext)
}

type LinkProps = ComponentProps<'a'> & { to: string; type?: NavType }

/** An anchor that navigates in place; modifier clicks keep the browser's behavior. */
export function Link({ to, type = 'nav-same', onClick, ...rest }: LinkProps) {
  const { navigate } = useRouter()
  const handleClick = (event: MouseEvent<HTMLAnchorElement>) => {
    onClick?.(event)
    const plain = event.button === 0 && !(event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
    if (event.defaultPrevented || !plain) return
    event.preventDefault()
    navigate(to, type)
  }
  return <a href={to} onClick={handleClick} {...rest} />
}
