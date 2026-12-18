import { ViewTransition } from 'react'

import { categoryLabel, type Recipe } from '../api'
import { Link } from '../router'

interface Props {
  recipe: Recipe
  href: string
  duplicate?: boolean
  onInBook: (inBook: boolean) => void
}

export function RecipeCard({ recipe, href, duplicate = false, onInBook }: Props) {
  return (
    <article className={recipe.in_book ? 'card' : 'card card-out'}>
      <Link to={href} type="nav-forward" className="card-link">
        <span className="card-photo">
          <ViewTransition name={`photo-${recipe.id}`} share="morph" default="none">
            {recipe.photo_url ? (
              <img src={recipe.photo_url} alt="" loading="lazy" />
            ) : (
              <span className="card-initial" aria-hidden="true">
                {recipe.title.trim().charAt(0).toUpperCase()}
              </span>
            )}
          </ViewTransition>
          {recipe.reviewed && !duplicate ? null : (
            <span className="card-badges">
              {recipe.reviewed ? null : <span className="badge">À vérifier</span>}
              {duplicate ? <span className="badge neutral">Doublon ?</span> : null}
            </span>
          )}
        </span>
        <h2 className="card-title">{recipe.title}</h2>
        <span className="card-cat">{categoryLabel(recipe.category)}</span>
      </Link>
      <label className="switch card-book">
        <input type="checkbox" role="switch" checked={recipe.in_book} onChange={(e) => onInBook(e.target.checked)} />
        Dans le livre
      </label>
    </article>
  )
}
