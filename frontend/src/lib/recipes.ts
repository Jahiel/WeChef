import { ApiError, errorText, type Category, type Draft, type Ingredient, type Recipe, type RecipeEdit } from '../api'

export interface Filters {
  category: string
  tag: string
  reviewed: string // "oui", "non" or ""
}

export function parseFilters(query: string): Filters {
  const params = new URLSearchParams(query)
  return {
    category: params.get('category') ?? '',
    tag: params.get('tag') ?? '',
    reviewed: params.get('reviewed') ?? '',
  }
}

export function filterRecipes(recipes: Recipe[], filters: Filters): Recipe[] {
  const reviewed = filters.reviewed === 'oui' ? true : filters.reviewed === 'non' ? false : null
  return recipes.filter(
    (recipe) =>
      (!filters.category || recipe.category === filters.category) &&
      (!filters.tag || recipe.tags.includes(filters.tag)) &&
      (reviewed === null || recipe.reviewed === reviewed),
  )
}

function folded(text: string): string {
  return text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
}

/** Typed search: every word must appear in the title or a tag, accents and case ignored. */
export function matchesSearch(recipe: Recipe, search: string): boolean {
  const haystack = folded([recipe.title, ...recipe.tags].join(' '))
  return folded(search)
    .split(/\s+/)
    .every((word) => haystack.includes(word))
}

const SIMILAR_TITLE_SCORE = 0.75

function titleWords(title: string): Set<string> {
  const words = folded(title).split(/[^a-z0-9]+/)
  // Drop short words (de, la, au…) and plural marks so "Pâtes à la carbonara" meets "pates carbonara".
  return new Set(words.filter((w) => w.length > 2).map((w) => (w.length > 3 ? w.replace(/[sx]$/, '') : w)))
}

function dice(a: Set<string>, b: Set<string>): number {
  if (a.size === 0 || b.size === 0) return 0
  let shared = 0
  for (const word of a) if (b.has(word)) shared++
  return (2 * shared) / (a.size + b.size)
}

/** Likely duplicates: recipes whose titles share most words, keyed by recipe id. */
export function similarRecipes(recipes: Recipe[]): Map<string, Recipe[]> {
  const words = recipes.map((recipe) => titleWords(recipe.title))
  const similar = new Map<string, Recipe[]>()
  const add = (id: string, other: Recipe) => similar.set(id, [...(similar.get(id) ?? []), other])
  for (let i = 0; i < recipes.length; i++) {
    for (let j = i + 1; j < recipes.length; j++) {
      if (dice(words[i], words[j]) >= SIMILAR_TITLE_SCORE) {
        add(recipes[i].id, recipes[j])
        add(recipes[j].id, recipes[i])
      }
    }
  }
  return similar
}

export function allTags(recipes: Recipe[]): string[] {
  return [...new Set(recipes.flatMap((recipe) => recipe.tags))].sort((a, b) =>
    a.localeCompare(b, 'fr'),
  )
}

export interface IngredientRow {
  key: number
  name: string
  quantity: string
  unit: string
}

export interface StepRow {
  key: number
  text: string
}

/** The editor's state: inputs hold strings, rows carry a stable key for reordering. */
export interface RecipeForm {
  title: string
  category: Category
  servings: string
  prep_time_min: string
  cook_time_min: string
  ingredients: IngredientRow[]
  steps: StepRow[]
  tags: string[]
  reviewed: boolean
  in_book: boolean
  notes: string
}

let nextKey = 1

export function rowKey(): number {
  return nextKey++
}

function ingredientRows(ingredients: Ingredient[]): IngredientRow[] {
  return ingredients.map((i) => ({ key: rowKey(), name: i.name, quantity: i.quantity ?? '', unit: i.unit ?? '' }))
}

function stepRows(steps: string[]): StepRow[] {
  return steps.map((text) => ({ key: rowKey(), text }))
}

export function toForm(recipe: RecipeEdit): RecipeForm {
  return {
    title: recipe.title,
    category: recipe.category,
    servings: recipe.servings?.toString() ?? '',
    prep_time_min: recipe.prep_time_min?.toString() ?? '',
    cook_time_min: recipe.cook_time_min?.toString() ?? '',
    ingredients: ingredientRows(recipe.ingredients),
    steps: stepRows(recipe.steps),
    tags: recipe.tags,
    reviewed: recipe.reviewed,
    in_book: recipe.in_book,
    notes: recipe.notes,
  }
}

function numberText(value: number | null, current: string): string {
  return value === null ? current : value.toString()
}

/** The wizard after a scan or a pasted text: what the draft found replaces the field, what it
    did not find stays as typed. Notes typed by hand win over the draft's. */
export function fillForm(current: RecipeForm, draft: Draft): RecipeForm {
  return {
    ...current,
    title: draft.title || current.title,
    category: draft.category ?? current.category,
    servings: numberText(draft.servings, current.servings),
    prep_time_min: numberText(draft.prep_time_min, current.prep_time_min),
    cook_time_min: numberText(draft.cook_time_min, current.cook_time_min),
    ingredients: draft.ingredients.length ? ingredientRows(draft.ingredients) : current.ingredients,
    steps: draft.steps.length ? stepRows(draft.steps) : current.steps,
    tags: draft.tags.length ? draft.tags : current.tags,
    notes: current.notes || draft.notes,
  }
}

/** The editor after "Compléter avec Gemini". A translation (`replace`) takes the draft's title,
    ingredients and steps; otherwise the draft only fills an empty list. Nothing else changes. */
export function completeForm(current: RecipeForm, draft: Draft, replace: boolean): RecipeForm {
  const hasIngredients = current.ingredients.some((row) => row.name.trim())
  const hasSteps = current.steps.some((row) => row.text.trim())
  return {
    ...current,
    title: replace && draft.title ? draft.title : current.title,
    ingredients:
      draft.ingredients.length && (replace || !hasIngredients) ? ingredientRows(draft.ingredients) : current.ingredients,
    steps: draft.steps.length && (replace || !hasSteps) ? stepRows(draft.steps) : current.steps,
    notes: current.notes || draft.notes,
  }
}

/** "anglais" for "en"; the code itself when the browser does not know it. */
export function languageName(code: string): string {
  try {
    return new Intl.DisplayNames(['fr'], { type: 'language' }).of(code) ?? code
  } catch {
    return code
  }
}

/** What an imported draft still lacks, for the "à vérifier" panel. */
export function missingParts(form: RecipeForm, language: string | null): string[] {
  const missing: string[] = []
  if (!form.ingredients.some((row) => row.name.trim())) missing.push('ingrédients à compléter')
  if (!form.steps.some((row) => row.text.trim())) missing.push('étapes à compléter')
  if (language && language !== 'fr') missing.push(`texte d’origine en ${languageName(language)}`)
  return missing
}

/** A recipe typed by hand: one empty row of each kind, already reviewed. */
export function emptyForm(): RecipeForm {
  return {
    title: '',
    category: 'plat',
    servings: '',
    prep_time_min: '',
    cook_time_min: '',
    ingredients: [{ key: rowKey(), name: '', quantity: '', unit: '' }],
    steps: [{ key: rowKey(), text: '' }],
    tags: [],
    reviewed: true,
    in_book: true,
    notes: '',
  }
}

function toNumber(value: string): number | null {
  return value.trim() === '' ? null : Number(value)
}

export function toPayload(form: RecipeForm): RecipeEdit {
  return {
    title: form.title,
    category: form.category,
    servings: toNumber(form.servings),
    prep_time_min: toNumber(form.prep_time_min),
    cook_time_min: toNumber(form.cook_time_min),
    ingredients: form.ingredients
      .filter((row) => row.name.trim())
      .map((row) => ({ name: row.name, quantity: row.quantity || null, unit: row.unit || null })),
    steps: form.steps.map((row) => row.text),
    tags: form.tags,
    reviewed: form.reviewed,
    in_book: form.in_book,
    notes: form.notes,
  }
}

/** Two forms are equal when they would send the same payload. */
export function sameForm(a: RecipeForm, b: RecipeForm): boolean {
  return JSON.stringify(toPayload(a)) === JSON.stringify(toPayload(b))
}

export function move<T>(items: T[], from: number, to: number): T[] {
  if (to < 0 || to >= items.length || from === to) return items
  const next = items.slice()
  const [item] = next.splice(from, 1)
  next.splice(to, 0, item)
  return next
}

/** Normalize typed tags the way the server does, so the chips match what gets saved. */
export function cleanTags(text: string): string[] {
  return text
    .split(',')
    .map((tag) => tag.trim().replace(/^#/, '').trim().toLowerCase().slice(0, 40))
    .filter(Boolean)
}

export const FIELD_LABELS: Record<string, string> = {
  title: 'titre',
  category: 'catégorie',
  servings: 'personnes',
  prep_time_min: 'préparation',
  cook_time_min: 'cuisson',
  ingredients: 'ingrédients',
  steps: 'étapes',
  tags: 'étiquettes',
  notes: 'notes',
}

/** What a failed save says: the invalid fields by name, or the server's message. */
export function saveErrorText(error: unknown): string {
  const fields = error instanceof ApiError ? error.fields : []
  return fields.length
    ? `Champs invalides : ${fields.map((f) => FIELD_LABELS[f] ?? f).join(', ')}.`
    : errorText(error)
}
