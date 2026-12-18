const AGO = new Intl.RelativeTimeFormat('fr', { numeric: 'auto', style: 'short' })
const UNITS: ReadonlyArray<[Intl.RelativeTimeFormatUnit, number]> = [
  ['day', 86_400_000],
  ['hour', 3_600_000],
  ['minute', 60_000],
]

/** "il y a 2 h", "hier", "à l’instant"; null for a missing or unreadable date. */
export function ago(iso: string | null, now: Date = new Date()): string | null {
  const time = iso === null ? NaN : new Date(iso).getTime()
  if (Number.isNaN(time)) return null
  const elapsed = Math.max(0, now.getTime() - time)
  for (const [unit, size] of UNITS) {
    if (elapsed >= size) return AGO.format(-Math.floor(elapsed / size), unit)
  }
  return 'à l’instant'
}

/** "Synchronisée il y a 2 h" or "Jamais synchronisée" for a collection row. */
export function lastSyncText(lastSyncedAt: string | null, now?: Date): string {
  const when = ago(lastSyncedAt, now)
  return when === null ? 'Jamais synchronisée' : `Synchronisée ${when}`
}

/** "@pseudo" from a collection URL (https://www.tiktok.com/@pseudo/collection/…), or null. */
export function collectionHandle(url: string): string | null {
  return /^\/(@[^/]+)\//.exec(URL.canParse(url) ? new URL(url).pathname : '')?.[1] ?? null
}
