import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'

import type { Collection } from '../api'
import { CollectionRow } from './CollectionRow'

const collection: Collection = {
  id: '0123abcd',
  name: '<script>alert(1)</script>',
  url: 'https://www.tiktok.com/@chef/collection/Apero-1',
  category: null,
  last_synced_at: null,
}

const noop = async () => {}

it('renders the collection name as text and says it was never synced', () => {
  const html = renderToStaticMarkup(
    <CollectionRow collection={collection} busy={false} onSync={noop} onSave={noop} onRemove={noop} />,
  )

  expect(html).not.toContain('<script>')
  expect(html).toContain('&lt;script&gt;alert(1)&lt;/script&gt;')
  expect(html).toContain('Jamais synchronisée')
  expect(html).toContain('href="https://www.tiktok.com/@chef/collection/Apero-1"')
})

it('disables the sync button while a sync runs', () => {
  const html = renderToStaticMarkup(
    <CollectionRow collection={collection} busy onSync={noop} onSave={noop} onRemove={noop} />,
  )

  expect(html).toMatch(/<button[^>]*disabled[^>]*>Synchroniser<\/button>/)
})

it.each([
  [null, 'Chapitre selon les mots-clés'],
  ['aperitif', 'Chapitre Apéritifs'],
] as const)('names the chapter %s files its recipes under', (category, expected) => {
  const html = renderToStaticMarkup(
    <CollectionRow collection={{ ...collection, category }} busy={false} onSync={noop} onSave={noop} onRemove={noop} />,
  )

  expect(html).toContain(expected)
})
