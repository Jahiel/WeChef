import { ViewTransition, type ReactNode } from 'react'

const BY_DIRECTION = { 'nav-forward': 'nav-forward', 'nav-back': 'nav-back', default: 'none' }

/** Page root: slides with the navigation direction, stays still on anything else. */
export function PageTransition({ children }: { children: ReactNode }) {
  return (
    <ViewTransition enter={BY_DIRECTION} exit={BY_DIRECTION} default="none">
      {children}
    </ViewTransition>
  )
}
