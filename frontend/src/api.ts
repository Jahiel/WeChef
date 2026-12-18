export type Category =
  | 'aperitif'
  | 'entree'
  | 'plat'
  | 'accompagnement'
  | 'dessert'
  | 'boisson'
  | 'base'

// Same labels and order as CATEGORY_LABELS in src/wechef/models.py (the book's chapters).
export const CATEGORIES: ReadonlyArray<{ value: Category; label: string }> = [
  { value: 'aperitif', label: 'Apéritifs' },
  { value: 'entree', label: 'Entrées' },
  { value: 'plat', label: 'Plats' },
  { value: 'accompagnement', label: 'Accompagnements' },
  { value: 'dessert', label: 'Desserts' },
  { value: 'boisson', label: 'Boissons' },
  { value: 'base', label: 'Bases, sauces et condiments' },
]

export function categoryLabel(category: Category): string {
  return CATEGORIES.find((c) => c.value === category)?.label ?? category
}

export interface Ingredient {
  name: string
  quantity: string | null
  unit: string | null
}

export interface RecipeEdit {
  title: string
  category: Category
  servings: number | null
  prep_time_min: number | null
  cook_time_min: number | null
  ingredients: Ingredient[]
  steps: string[]
  tags: string[]
  reviewed: boolean
  in_book: boolean
  notes: string
}

export interface Recipe extends RecipeEdit {
  id: string
  kind: 'video' | 'photo' | 'manual' // manual: typed in the web UI, no TikTok post
  source_url: string | null
  creator: string | null
  imported_at: string
  photo: string | null
  photo_url: string | null
  frames: string[]
}

/** A recipe read from text (photo scan, pasted text, Gemini backup); nothing guessed, so any
    field may be empty. Mirrors Draft in src/wechef/models.py plus the chapter its keywords name. */
export interface Draft {
  title: string
  category: Category | null
  servings: number | null
  prep_time_min: number | null
  cook_time_min: number | null
  ingredients: Ingredient[]
  steps: string[]
  notes: string
  tags: string[]
}

/** Mirrors Sources in src/wechef/models.py: the texts an imported recipe was read from. */
export interface Sources {
  caption: string
  subtitles: string
  image_text: string
  language: string | null // of the caption, as TikTok reports it ("fr", "en")
}

// Mirrors Collection / CollectionEdit in src/wechef/models.py.
export interface CollectionEdit {
  name: string | null // null: the server names it after the URL
  url: string
  category: Category | null // the book chapter of its recipes; null: their keywords decide
}

export interface Collection extends CollectionEdit {
  id: string
  name: string
  last_synced_at: string | null
}

export const COLLECTIONS_KEY = '/api/collections'
export const SYNC_STATUS_KEY = '/api/sync/status'

export interface SyncStatus {
  running: boolean
  error: string | null
  snapshot: {
    total: number
    done: number
    counts: { imported: number; failed: number }
  } | null
  failures: { post_id: string | null; url: string; message: string }[]
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly fields: string[] = [],
  ) {
    super(message)
  }
}

export function errorText(error: unknown): string {
  return error instanceof ApiError ? error.message : 'Serveur injoignable.'
}

export function fileUrl(recipeId: string, name: string): string {
  return `/api/recipes/${recipeId}/files/${name}`
}

interface Options {
  method?: string
  json?: unknown
  form?: FormData
}

/** Fetch an API route; the custom header is the CSRF guard the server requires. */
export async function request(path: string, { method = 'GET', json, form }: Options = {}) {
  const headers: Record<string, string> = { 'X-Requested-With': 'fetch' }
  if (json !== undefined) headers['Content-Type'] = 'application/json'
  const body = json !== undefined ? JSON.stringify(json) : form
  const response = await fetch(path, { method, headers, body })
  if (!response.ok) throw await toError(response)
  return response
}

export async function api<T>(path: string, options: Options = {}): Promise<T> {
  const response = await request(path, options)
  return response.status === 204 ? (undefined as T) : response.json()
}

async function toError(response: Response): Promise<ApiError> {
  let detail: unknown
  try {
    detail = (await response.json()).detail
  } catch {
    detail = undefined
  }
  if (typeof detail === 'string') return new ApiError(response.status, detail)
  if (Array.isArray(detail)) {
    const fields = detail.map((item) => String(item?.loc?.[1] ?? '')).filter(Boolean)
    return new ApiError(response.status, 'Formulaire invalide.', [...new Set(fields)])
  }
  return new ApiError(response.status, `Erreur ${response.status}.`)
}
