import { Component, Suspense, useLayoutEffect, type ReactNode } from 'react'
import { SWRConfig } from 'swr'

import { api, ApiError } from './api'
import { Nav } from './components/Nav'
import { useSyncWatch } from './components/SyncPanel'
import { PageTransition } from './components/transitions'
import { Collections } from './pages/Collections'
import { NewRecipe } from './pages/NewRecipe'
import { RecipeEditor } from './pages/RecipeEditor'
import { RecipeList } from './pages/RecipeList'
import { Link, matchRecipe, Router, useRouter } from './router'

export function App() {
  return (
    <Router>
      <SWRConfig value={{ fetcher: (key: string) => api(key) }}>
        <Shell />
      </SWRConfig>
    </Router>
  )
}

function Shell() {
  const { path, query } = useRouter()
  useSyncWatch()
  useLayoutEffect(() => {
    // Back/forward: restore where the page was; forward: start at the top.
    const state = window.history.state as { scrollY?: number } | null
    window.scrollTo({ top: state?.scrollY ?? 0 })
  }, [path, query])
  const recipeId = matchRecipe(path)
  // The editor and the wizard have their own bars on a phone: no tab bar there.
  const focus = recipeId !== null || path === '/recipes/new'
  return (
    <div className={focus ? 'app app-focus' : 'app'}>
      <Nav />
      <main className="main">
        <ErrorBoundary key={path}>
          <Suspense fallback={<Loading />}>
            {path === '/' ? (
              <RecipeList query={query} />
            ) : path === '/collections' ? (
              <Collections />
            ) : path === '/recipes/new' ? (
              <NewRecipe />
            ) : recipeId ? (
              <RecipeEditor key={recipeId} id={recipeId} query={query} />
            ) : (
              <Missing message="Page introuvable." />
            )}
          </Suspense>
        </ErrorBoundary>
      </main>
    </div>
  )
}

function Loading() {
  return (
    <PageTransition>
      <div className="skeleton-grid" aria-busy="true" aria-label="Chargement…">
        {Array.from({ length: 6 }, (_, index) => (
          <div key={index} className="skeleton" />
        ))}
      </div>
    </PageTransition>
  )
}

function Missing({ message }: { message: string }) {
  return (
    <PageTransition>
      <section className="empty missing">
        <h2>{message}</h2>
        <Link to="/" type="nav-back" className="button">
          Toutes les recettes
        </Link>
      </section>
    </PageTransition>
  )
}

class ErrorBoundary extends Component<{ children: ReactNode }, { error: unknown }> {
  state = { error: null as unknown }

  static getDerivedStateFromError(error: unknown) {
    return { error }
  }

  render() {
    const { error } = this.state
    if (error === null) return this.props.children
    const message =
      error instanceof ApiError && error.status === 404
        ? 'Recette introuvable.'
        : 'Le serveur ne répond pas. Rechargez la page.'
    return <Missing message={message} />
  }
}
