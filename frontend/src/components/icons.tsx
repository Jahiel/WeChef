// Stroke icons drawn in currentColor; decorative, the control around them carries the label.

const STROKE = { fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round' } as const

export function GridIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" {...STROKE}>
      <rect x="4" y="4" width="7" height="7" rx="1.5" />
      <rect x="13" y="4" width="7" height="7" rx="1.5" />
      <rect x="4" y="13" width="7" height="7" rx="1.5" />
      <rect x="13" y="13" width="7" height="7" rx="1.5" />
    </svg>
  )
}

export function CollectionIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" {...STROKE}>
      <path d="M9 18V6l10-2v12" />
      <circle cx="6.5" cy="18" r="2.5" />
      <circle cx="16.5" cy="16" r="2.5" />
    </svg>
  )
}

export function BookIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" {...STROKE}>
      <path d="M5 4.5A1.5 1.5 0 0 1 6.5 3H19v15H6.5A1.5 1.5 0 0 0 5 19.5z" />
      <path d="M5 19.5A1.5 1.5 0 0 0 6.5 21H19" />
    </svg>
  )
}

export function PlusIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" {...STROKE} strokeWidth={2.2}>
      <path d="M12 5v14M5 12h14" />
    </svg>
  )
}

export function BackIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" {...STROKE} strokeWidth={2}>
      <path d="M15 5l-7 7 7 7" />
    </svg>
  )
}

export function PencilIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" {...STROKE}>
      <path d="M4 20h4L19 9l-4-4L4 16z" />
      <path d="M13.5 6.5l4 4" />
    </svg>
  )
}

export function TrashIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" {...STROKE}>
      <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />
    </svg>
  )
}

/** The app icon, simplified for small sizes (no shadow, band or rule line). */
export function Logo() {
  return (
    <svg viewBox="0 0 180 180" aria-hidden="true">
      <rect width="180" height="180" fill="#A63D24" />
      <rect x="48" y="36" width="84" height="104" rx="6" fill="#FAF6EF" />
      <rect x="48" y="36" width="13" height="104" rx="4" fill="#E6DCCB" />
      <path d="M108 130h12v30l-6-5-6 5z" fill="#2A2520" />
      <g fill="#FAF6EF" stroke="#A63D24" strokeWidth="6" strokeLinejoin="round">
        <circle cx="84" cy="78" r="12" />
        <circle cx="108" cy="78" r="12" />
        <circle cx="96" cy="69" r="14" />
        <rect x="83" y="84" width="26" height="20" rx="2.5" />
      </g>
    </svg>
  )
}
