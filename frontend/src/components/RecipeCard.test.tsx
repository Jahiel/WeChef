import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'

import type { Recipe } from '../api'
import { RecipeCard } from './RecipeCard'

const recipe: Recipe = {
  id: '1',
  kind: 'video',
  source_url: 'https://www.tiktok.com/@chef/video/1',
  creator: null,
  imported_at: '2026-10-01T10:00:00Z',
  title: '<script>alert(1)</script>',
  category: 'plat',
  servings: null,
  prep_time_min: null,
  cook_time_min: null,
  ingredients: [],
  steps: [],
  tags: ['<b>x'],
  reviewed: false,
  in_book: true,
  notes: '',
  photo: null,
  photo_url: null,
  frames: [],
}

it('renders recipe text as text, never as markup', () => {
  const html = renderToStaticMarkup(<RecipeCard recipe={recipe} href="/recipes/1" onInBook={() => {}} />)

  expect(html).not.toContain('<script>')
  expect(html).not.toContain('<b>x')
  expect(html).toContain('&lt;script&gt;alert(1)&lt;/script&gt;')
  expect(html).toContain('À vérifier')
})
