import useSWR from 'swr'

import { COLLECTIONS_KEY, type Collection, type Recipe } from '../api'
import { Link, useRouter } from '../router'
import { BookDownload } from './BookDownload'
import { CollectionIcon, GridIcon, Logo, PlusIcon } from './icons'

/** Tab bar under 1024px, icon rail up to 1280px, labeled sidebar beyond (styles.css). */
export function Nav() {
  const { path } = useRouter()
  const { data: recipes } = useSWR<Recipe[]>('/api/recipes')
  const { data: collections } = useSWR<Collection[]>(COLLECTIONS_KEY)
  const onRecipes = path === '/' || (path.startsWith('/recipes/') && path !== '/recipes/new')
  return (
    <nav className="nav" aria-label="Navigation principale" style={{ viewTransitionName: 'nav' }}>
      <Link to="/" type="nav-back" className="nav-logo">
        <Logo />
        <span>WeChef</span>
      </Link>
      <Link to="/recipes/new" type="nav-forward" className="button nav-new">
        <PlusIcon />
        <span className="long">Nouvelle recette</span>
        <span className="short">Nouvelle</span>
      </Link>
      <ul className="nav-list">
        <li>
          <Link to="/" type="nav-back" className="nav-item" aria-current={onRecipes ? 'page' : undefined}>
            <GridIcon />
            Recettes
            {recipes ? <span className="nav-count">{recipes.length}</span> : null}
          </Link>
        </li>
        <li>
          <Link to="/collections" type="nav-forward" className="nav-item" aria-current={path === '/collections' ? 'page' : undefined}>
            <CollectionIcon />
            Collections
            {collections ? <span className="nav-count">{collections.length}</span> : null}
          </Link>
        </li>
        <li className="nav-book">
          <BookDownload tab />
        </li>
      </ul>
      <p className="nav-foot">Le livre de recettes de la maison</p>
    </nav>
  )
}
