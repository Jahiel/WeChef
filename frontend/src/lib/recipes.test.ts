import { describe, expect, it } from 'vitest'

import { ApiError, type Draft, type Recipe } from '../api'
import {
  cleanTags,
  completeForm,
  emptyForm,
  fillForm,
  filterRecipes,
  matchesSearch,
  missingParts,
  move,
  parseFilters,
  sameForm,
  saveErrorText,
  similarRecipes,
  toForm,
  toPayload,
} from './recipes'

function recipe(overrides: Partial<Recipe> = {}): Recipe {
  return {
    id: '7000000000000000001',
    kind: 'video',
    source_url: 'https://www.tiktok.com/@chef/video/7000000000000000001',
    creator: '@chef',
    imported_at: '2026-10-01T10:00:00Z',
    title: 'Rillettes de thon',
    category: 'aperitif',
    servings: 4,
    prep_time_min: null,
    cook_time_min: 5,
    ingredients: [{ name: 'thon', quantity: '1', unit: 'boîte' }],
    steps: ['Écraser.'],
    tags: ['thon', 'apéro'],
    reviewed: false,
    in_book: true,
    notes: '',
    photo: 'photo.jpg',
    photo_url: '/api/recipes/7000000000000000001/files/photo.jpg?v=1',
    frames: [],
    ...overrides,
  }
}

function draft(overrides: Partial<Draft> = {}): Draft {
  return {
    title: '',
    category: null,
    servings: null,
    prep_time_min: null,
    cook_time_min: null,
    ingredients: [],
    steps: [],
    notes: '',
    tags: [],
    ...overrides,
  }
}

describe('matchesSearch', () => {
  it.each([
    ['', true],
    ['rillettes', true],
    ['THON rillettes', true],
    ['apero', true],
    ['rillettes poulet', false],
  ])('matches %j: %s', (search, expected) => {
    expect(matchesSearch(recipe(), search)).toBe(expected)
  })
})

describe('filterRecipes', () => {
  const recipes = [
    recipe(),
    recipe({ id: '2', category: 'dessert', tags: ['chocolat'], reviewed: true }),
  ]

  it('keeps everything without filters', () => {
    expect(filterRecipes(recipes, parseFilters(''))).toHaveLength(2)
  })

  it('combines category, tag and reviewed', () => {
    expect(filterRecipes(recipes, parseFilters('category=dessert')).map((r) => r.id)).toEqual(['2'])
    expect(filterRecipes(recipes, parseFilters('tag=thon')).map((r) => r.id)).toEqual(['7000000000000000001'])
    expect(filterRecipes(recipes, parseFilters('reviewed=non')).map((r) => r.id)).toEqual(['7000000000000000001'])
    expect(filterRecipes(recipes, parseFilters('category=dessert&reviewed=non'))).toEqual([])
  })
})

describe('toPayload', () => {
  it('turns blank numbers into null and drops nameless ingredients', () => {
    const form = toForm(recipe())
    form.servings = ''
    form.cook_time_min = ' 12 '
    form.ingredients.push({ key: 99, name: '  ', quantity: '2', unit: 'g' })
    const payload = toPayload(form)
    expect(payload.servings).toBeNull()
    expect(payload.cook_time_min).toBe(12)
    expect(payload.ingredients).toEqual([{ name: 'thon', quantity: '1', unit: 'boîte' }])
  })

  it('round-trips a recipe unchanged', () => {
    const r = recipe({ notes: 'Meilleur le lendemain.\nServir frais.' })
    const { title, category, servings, prep_time_min, cook_time_min, ingredients, steps, tags, notes } = r
    expect(toPayload(toForm(r))).toEqual({
      title, category, servings, prep_time_min, cook_time_min, ingredients, steps, tags, notes,
      reviewed: false,
      in_book: true,
    })
  })

  it('ignores row keys when comparing forms', () => {
    expect(sameForm(toForm(recipe()), toForm(recipe()))).toBe(true)
    const edited = toForm(recipe())
    edited.title = 'Autre'
    expect(sameForm(toForm(recipe()), edited)).toBe(false)
  })
})

describe('move', () => {
  it('reorders within bounds and leaves the list alone otherwise', () => {
    expect(move(['a', 'b', 'c'], 0, 1)).toEqual(['b', 'a', 'c'])
    expect(move(['a', 'b', 'c'], 2, 1)).toEqual(['a', 'c', 'b'])
    const same = ['a', 'b']
    expect(move(same, 0, -1)).toBe(same)
    expect(move(same, 1, 2)).toBe(same)
  })
})

describe('cleanTags', () => {
  it('normalizes like the server', () => {
    expect(cleanTags(' #Thon, apéro ,, THON')).toEqual(['thon', 'apéro', 'thon'])
  })
})

describe('similarRecipes', () => {
  it('pairs titles that differ by accents, stop words and plurals', () => {
    const a = recipe({ id: '1', title: 'Pâtes à la carbonara' })
    const b = recipe({ id: '2', title: 'Pate carbonara' })
    const c = recipe({ id: '3', title: 'Gratin de courgettes' })
    const similar = similarRecipes([a, b, c])
    expect(similar.get('1')).toEqual([b])
    expect(similar.get('2')).toEqual([a])
    expect(similar.has('3')).toBe(false)
  })

  it('does not pair dishes that only share one word', () => {
    const similar = similarRecipes([
      recipe({ id: '1', title: 'Gâteau au chocolat' }),
      recipe({ id: '2', title: 'Mousse au chocolat' }),
      recipe({ id: '3', title: 'Tiramisu' }),
      recipe({ id: '4', title: 'Tiramisu aux spéculoos' }),
    ])
    expect(similar.size).toBe(0)
  })
})

describe('a recipe typed by hand', () => {
  it('starts reviewed, in the book, with empty rows that send nothing', () => {
    const payload = toPayload(emptyForm())
    expect(payload).toMatchObject({ title: '', reviewed: true, in_book: true, ingredients: [] })
  })

  it('names the invalid fields of a failed save', () => {
    expect(saveErrorText(new ApiError(422, 'Formulaire invalide.', ['title', 'servings']))).toBe(
      'Champs invalides : titre, personnes.',
    )
    expect(saveErrorText(new ApiError(409, 'Déjà là.'))).toBe('Déjà là.')
    expect(saveErrorText(new TypeError('fetch failed'))).toBe('Serveur injoignable.')
  })
})

describe('fillForm', () => {
  it('takes what the scan read', () => {
    const read = draft({
      title: 'Crêpes',
      category: 'dessert',
      servings: 4,
      ingredients: [{ name: 'farine', quantity: '250', unit: 'g' }],
      steps: ['Mélanger.'],
      tags: ['crepes'],
    })

    const payload = toPayload(fillForm(emptyForm(), read))

    expect(payload).toMatchObject({
      title: 'Crêpes',
      category: 'dessert',
      servings: 4,
      ingredients: [{ name: 'farine', quantity: '250', unit: 'g' }],
      steps: ['Mélanger.'],
      tags: ['crepes'],
    })
  })

  it('keeps what the scan did not find', () => {
    const typed = toForm(recipe({ title: 'Rillettes', category: 'aperitif', servings: 4 }))

    const payload = toPayload(fillForm(typed, draft()))

    expect(payload).toMatchObject({ title: 'Rillettes', category: 'aperitif', servings: 4, steps: ['Écraser.'] })
  })

  it('pre-fills the notes the scan read', () => {
    const payload = toPayload(fillForm(emptyForm(), draft({ notes: 'Meilleur le lendemain.' })))

    expect(payload.notes).toBe('Meilleur le lendemain.')
  })

  it('keeps notes typed by hand over the scanned ones', () => {
    const typed = { ...emptyForm(), notes: 'De ma grand-mère.' }

    const payload = toPayload(fillForm(typed, draft({ notes: 'Meilleur le lendemain.' })))

    expect(payload.notes).toBe('De ma grand-mère.')
  })

  it('keeps the wizard switches', () => {
    const payload = toPayload(fillForm({ ...emptyForm(), in_book: false }, draft({ title: 'Crêpes' })))

    expect(payload).toMatchObject({ reviewed: true, in_book: false })
  })
})

describe('completeForm', () => {
  const proposal = draft({
    title: 'Tuna rillettes',
    ingredients: [{ name: 'thon', quantity: '2', unit: 'boîte' }],
    steps: ['Mélanger.', 'Servir frais.'],
    notes: 'Se garde 2 jours.',
  })

  it('fills empty ingredients and steps of a French recipe', () => {
    const empty = toForm(recipe({ ingredients: [], steps: [] }))

    const payload = toPayload(completeForm(empty, proposal, false))

    expect(payload).toMatchObject({
      title: 'Rillettes de thon',
      ingredients: [{ name: 'thon', quantity: '2', unit: 'boîte' }],
      steps: ['Mélanger.', 'Servir frais.'],
    })
  })

  it('leaves ingredients and steps already there in a French recipe', () => {
    const payload = toPayload(completeForm(toForm(recipe()), proposal, false))

    expect(payload).toMatchObject({ ingredients: [{ name: 'thon', quantity: '1', unit: 'boîte' }], steps: ['Écraser.'] })
  })

  it('replaces title, ingredients and steps of a recipe in another language', () => {
    const payload = toPayload(completeForm(toForm(recipe()), proposal, true))

    expect(payload).toMatchObject({
      title: 'Tuna rillettes',
      ingredients: [{ name: 'thon', quantity: '2', unit: 'boîte' }],
      steps: ['Mélanger.', 'Servir frais.'],
    })
  })

  it('adds the notes when there are none', () => {
    const payload = toPayload(completeForm(toForm(recipe()), proposal, false))

    expect(payload.notes).toBe('Se garde 2 jours.')
  })

  it('keeps the rest of the form', () => {
    const payload = toPayload(completeForm(toForm(recipe({ notes: 'À moi.' })), proposal, true))

    expect(payload).toMatchObject({ category: 'aperitif', servings: 4, cook_time_min: 5, notes: 'À moi.', tags: ['thon', 'apéro'] })
  })
})

describe('missingParts', () => {
  it.each([
    ['an empty draft', recipe({ ingredients: [], steps: [] }), null, ['ingrédients à compléter', 'étapes à compléter']],
    ['a complete French recipe', recipe(), 'fr', []],
    ['an English caption', recipe(), 'en', ['texte d’origine en anglais']],
  ])('lists what %s lacks', (_, value, language, expected) => {
    expect(missingParts(toForm(value), language)).toEqual(expected)
  })
})
