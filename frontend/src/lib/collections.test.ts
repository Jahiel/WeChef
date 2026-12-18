import { describe, expect, it } from 'vitest'

import { ago, collectionHandle, lastSyncText } from './collections'

const NOW = new Date('2026-11-01T12:00:00Z')

describe('lastSyncText', () => {
  it.each([null, 'not a date'])('says never synced for %s', (value) => {
    expect(lastSyncText(value, NOW)).toBe('Jamais synchronisée')
  })

  it('says how long ago the last sync was', () => {
    expect(lastSyncText('2026-11-01T10:00:00Z', NOW).replace(/\s/g, ' ')).toBe('Synchronisée il y a 2 h')
  })
})

describe('ago', () => {
  it.each([
    ['2026-11-01T11:59:30Z', 'à l’instant'],
    ['2026-11-01T11:45:00Z', 'il y a 15 min'],
    ['2026-10-31T11:00:00Z', 'hier'],
    ['2026-10-28T12:00:00Z', 'il y a 4 j'],
    ['2026-11-01T13:00:00Z', 'à l’instant'], // a clock slightly ahead is not the future
  ])('formats %s as %s', (iso, text) => {
    expect(ago(iso, NOW)?.replace(/\s/g, ' ')).toBe(text)
  })
})

describe('collectionHandle', () => {
  it.each([
    ['https://www.tiktok.com/@chef/collection/Apero-1', '@chef'],
    ['https://www.tiktok.com/collection/x', null],
    ['not a url', null],
  ])('reads %s as %s', (url, handle) => {
    expect(collectionHandle(url)).toBe(handle)
  })
})
