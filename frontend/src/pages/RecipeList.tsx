import { useDeferredValue, useMemo, useState, ViewTransition } from 'react'
import useSWR from 'swr'

import { api, categoryLabel, CATEGORIES, errorText, type Recipe } from '../api'
import { BookDownload } from '../components/BookDownload'
import { PlusIcon } from '../components/icons'
import { RecipeCard } from '../components/RecipeCard'
import { SyncCard } from '../components/SyncPanel'
import { PageTransition } from '../components/transitions'
import { allTags, filterRecipes, matchesSearch, parseFilters, similarRecipes, type Filters } from '../lib/recipes'
import { Link, useRouter } from '../router'

export const RECIPES_KEY = '/api/recipes'

const REVIEW_CHOICES = [
  { value: '', label: 'Toutes' },
  { value: 'oui', label: 'Vérifiées' },
  { value: 'non', label: 'À vérifier' },
]

function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`
}

export function RecipeList({ query }: { query: string }) {
  const { data, mutate } = useSWR<Recipe[]>(RECIPES_KEY, { suspense: true })
  const recipes = data as Recipe[] // suspense mode: the data is there once we render
  const { navigate } = useRouter()
  const [notice, setNotice] = useState<string | null>(null)
  // shortcut: the search lives in the page state, not the URL, so it resets when leaving the list;
  // move it to the query string with replaceState if keeping it across pages matters.
  const [search, setSearch] = useState('')
  const deferredSearch = useDeferredValue(search)
  const filters = parseFilters(query)
  const shown = filterRecipes(recipes, filters).filter((recipe) => matchesSearch(recipe, deferredSearch))
  const similar = useMemo(() => similarRecipes(recipes), [recipes])
  const tags = useMemo(() => allTags(recipes), [recipes])
  const toReview = recipes.filter((recipe) => !recipe.reviewed).length
  const suffix = query ? `?${query}` : ''
  const filtered = Boolean(query || search.trim())

  const setFilter = (name: keyof Filters, value: string) => {
    const params = new URLSearchParams(query)
    if (value) params.set(name, value)
    else params.delete(name)
    navigate(params.size ? `/?${params}` : '/')
  }
  const clearFilters = () => {
    setSearch('')
    if (query) navigate('/')
  }

  const setInBook = async (recipe: Recipe, inBook: boolean) => {
    const patch = (list: Recipe[], updated: Recipe) =>
      list.map((item) => (item.id === updated.id ? updated : item))
    try {
      await mutate(
        api<Recipe>(`${RECIPES_KEY}/${recipe.id}/in-book`, {
          method: 'POST',
          json: { in_book: inBook },
        }).then((updated) => patch(recipes, updated)),
        { optimisticData: patch(recipes, { ...recipe, in_book: inBook }), rollbackOnError: true, revalidate: false },
      )
      setNotice(null)
    } catch (error) {
      setNotice(errorText(error))
    }
  }

  const active = [
    filters.category ? categoryLabel(filters.category as Recipe['category']) : '',
    filters.reviewed === 'oui' ? 'vérifiées' : filters.reviewed === 'non' ? 'à vérifier' : '',
    filters.tag,
    search.trim() ? `« ${search.trim()} »` : '',
  ].filter(Boolean)

  return (
    <PageTransition>
      <section className="list">
        <header className="page-head">
          <div>
            <h1>Mes recettes</h1>
            <p className="meta">
              {plural(recipes.length, 'recette', 'recettes')}
              {toReview > 0 ? ` · ${toReview} à vérifier` : ''}
            </p>
          </div>
          <BookDownload />
        </header>

        <SyncCard />

        <div className="list-body">
          <form className="filters" role="search" onSubmit={(event) => event.preventDefault()}>
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Rechercher une recette"
              aria-label="Rechercher une recette"
              enterKeyHint="search"
            />
            <fieldset className="filter-group">
              <legend className="label visually-hidden">Catégorie</legend>
              <div className="chips">
                <label className="chip">
                  <input type="radio" name="category" checked={!filters.category} onChange={() => setFilter('category', '')} />
                  Toutes <span className="count">{recipes.length}</span>
                </label>
                {CATEGORIES.map((category) => {
                  const count = recipes.filter((recipe) => recipe.category === category.value).length
                  return (
                    <label key={category.value} className="chip">
                      <input
                        type="radio"
                        name="category"
                        checked={filters.category === category.value}
                        disabled={count === 0 && filters.category !== category.value}
                        onChange={() => setFilter('category', category.value)}
                      />
                      {category.label} <span className="count">{count}</span>
                    </label>
                  )
                })}
              </div>
            </fieldset>
            <div className="filter-row">
              <fieldset className="filter-group">
                <legend className="label visually-hidden">Vérification</legend>
                <div className="segmented">
                  {REVIEW_CHOICES.map((choice) => (
                    <label key={choice.value}>
                      <input type="radio" name="reviewed" checked={filters.reviewed === choice.value} onChange={() => setFilter('reviewed', choice.value)} />
                      {choice.label}
                    </label>
                  ))}
                </div>
              </fieldset>
              {tags.length > 0 ? (
                <>
                  <select className="tag-select" aria-label="Étiquette" value={filters.tag} onChange={(e) => setFilter('tag', e.target.value)}>
                    <option value="">Toutes les étiquettes</option>
                    {tags.map((tag) => (
                      <option key={tag} value={tag}>
                        {tag}
                      </option>
                    ))}
                  </select>
                  <div className="filter-group tag-chips" role="group" aria-label="Étiquettes">
                    {tags.map((tag) => (
                      <button
                        key={tag}
                        type="button"
                        className="chip"
                        aria-pressed={filters.tag === tag}
                        onClick={() => setFilter('tag', filters.tag === tag ? '' : tag)}
                      >
                        {tag}
                      </button>
                    ))}
                  </div>
                </>
              ) : null}
              {filtered ? (
                <button type="button" className="ghost" onClick={clearFilters}>
                  Effacer les filtres
                </button>
              ) : null}
            </div>
          </form>

          <div className="results">
            <p className="results-line" aria-live="polite">
              {plural(shown.length, 'recette', 'recettes')}
              {active.length ? ` · ${active.join(' · ')}` : ''}
            </p>
            {notice ? (
              <p className="msg error" role="alert">
                {notice}
              </p>
            ) : null}
            {shown.length === 0 ? (
              recipes.length === 0 ? (
                <div className="empty">
                  <h2>Aucune recette pour l’instant</h2>
                  <p>Ajoutez une collection TikTok puis lancez la synchronisation, ou créez une recette à la main.</p>
                  <Link to="/recipes/new" type="nav-forward" className="button primary">
                    Nouvelle recette
                  </Link>
                </div>
              ) : (
                <div className="empty">
                  <h2>Aucune recette</h2>
                  <p>Aucun résultat pour ces filtres.</p>
                  <button type="button" onClick={clearFilters}>
                    Effacer les filtres
                  </button>
                </div>
              )
            ) : (
              <ul className="grid">
                {shown.map((recipe) => (
                  <ViewTransition key={recipe.id}>
                    <li>
                      <RecipeCard
                        recipe={recipe}
                        href={`/recipes/${recipe.id}${suffix}`}
                        duplicate={similar.has(recipe.id)}
                        onInBook={(inBook) => setInBook(recipe, inBook)}
                      />
                    </li>
                  </ViewTransition>
                ))}
              </ul>
            )}
          </div>
        </div>

        <Link to="/recipes/new" type="nav-forward" className="button primary fab">
          <PlusIcon />
          Ajouter
        </Link>
      </section>
    </PageTransition>
  )
}
