import { useEffect, useRef, useState, useTransition, type FormEvent } from 'react'
import { useSWRConfig } from 'swr'

import { api, type Draft, type Recipe } from '../api'
import { PhotoPicker } from '../components/PhotoPicker'
import { HeadFields, IngredientRows, NotesField, StepRows, TitleField, type UpdateField } from '../components/RecipeFields'
import { RecipeScan } from '../components/RecipeScan'
import { TagInput } from '../components/TagInput'
import { PageTransition } from '../components/transitions'
import { emptyForm, fillForm, sameForm, saveErrorText, toPayload } from '../lib/recipes'
import { Link, useRouter } from '../router'
import { RECIPES_KEY } from './RecipeList'

const STEPS = ['Recette', 'Ingrédients', 'Étapes', 'Photo']
const LAST_FORM_STEP = 2 // its button creates the recipe; the photo step needs the recipe id

/** A recipe typed by hand, one step at a time; the photo comes once the recipe exists. */
export function NewRecipe() {
  const { mutate } = useSWRConfig()
  const { navigate } = useRouter()
  const [blank] = useState(emptyForm)
  const [form, setForm] = useState(blank)
  const [step, setStep] = useState(0)
  const [recipe, setRecipe] = useState<Recipe | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [creating, startCreate] = useTransition()
  const formRef = useRef<HTMLFormElement>(null)
  const dirty = recipe === null && !sameForm(form, blank)

  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  useEffect(() => {
    // Not on the first step: on a phone, focusing the title would open the keyboard over the scan.
    if (step > 0) formRef.current?.querySelector<HTMLElement>('input, textarea')?.focus()
  }, [step])

  const update: UpdateField = (field, value) => setForm((current) => ({ ...current, [field]: value }))

  // The scan fills what it read; the wizard's own choices and typed notes stay.
  const scanned = (draft: Draft) => setForm((current) => fillForm(current, draft))

  const next = (event: FormEvent) => {
    event.preventDefault()
    if (step < LAST_FORM_STEP) {
      setStep(step + 1)
      return
    }
    startCreate(async () => {
      try {
        const created = await api<Recipe>(RECIPES_KEY, { method: 'POST', json: toPayload(form) })
        setRecipe(created)
        setError(null)
        setStep(LAST_FORM_STEP + 1)
        mutate(RECIPES_KEY)
      } catch (failure) {
        setError(saveErrorText(failure))
      }
    })
  }

  const photoChanged = (updated: Recipe) => {
    setRecipe(updated)
    mutate(RECIPES_KEY)
  }

  const finish = async (created: Recipe) => {
    await mutate(`${RECIPES_KEY}/${created.id}`, created, { revalidate: false }) // the editor opens at once
    navigate(`/recipes/${created.id}`, 'nav-forward')
  }

  return (
    <PageTransition>
      <section className="wizard">
        <header className="page-head">
          <h1>Nouvelle recette</h1>
          <Link to="/" type="nav-back" className="button ghost">
            Abandonner
          </Link>
        </header>
        <ol className="stepper">
          {STEPS.map((label, index) => (
            <li key={label} className={index < step ? 'done' : undefined} aria-current={index === step ? 'step' : undefined}>
              <span className="dot" aria-hidden="true" />
              {label}
            </li>
          ))}
        </ol>

        {recipe ? (
          <div className="wizard-body">
            <div className="field">
              <span>Choisissez une photo</span>
              <p className="meta">La recette est créée. Ajoutez une photo, ou passez cette étape.</p>
            </div>
            <PhotoPicker recipe={recipe} onChange={photoChanged} />
          </div>
        ) : (
          <div className="wizard-body">
            {step === 0 ? <RecipeScan onRead={scanned} /> : null}
            <form ref={formRef} id="wizard-form" onSubmit={next}>
              {step === 0 ? (
                <>
                  <TitleField form={form} update={update} />
                  <HeadFields form={form} update={update} />
                </>
              ) : null}
              {step === 1 ? <IngredientRows rows={form.ingredients} onChange={(rows) => update('ingredients', rows)} /> : null}
              {step === 2 ? (
                <>
                  <StepRows rows={form.steps} onChange={(rows) => update('steps', rows)} />
                  <NotesField value={form.notes} onChange={(notes) => update('notes', notes)} />
                  <div className="field">
                    {/* Explicit target: the chips' remove buttons must not catch label clicks. */}
                    <label htmlFor="tags-input">Étiquettes</label>
                    <TagInput id="tags-input" tags={form.tags} onChange={(tags) => update('tags', tags)} />
                  </div>
                </>
              ) : null}
            </form>
          </div>
        )}

        {/* Outside the form so it can stick to the bottom of the page; the submit button names the form. */}
        <footer className="wizard-bar">
          {recipe ? (
            <button type="button" className="primary next" onClick={() => finish(recipe)}>
              {recipe.photo_url ? 'Terminer' : 'Passer cette étape'}
            </button>
          ) : (
            <>
              {step > 0 ? (
                <button type="button" onClick={() => setStep(step - 1)} disabled={creating}>
                  Retour
                </button>
              ) : null}
              <span role="alert" className="msg error">
                {error}
              </span>
              <button type="submit" form="wizard-form" className="primary next" disabled={creating}>
                {step < LAST_FORM_STEP ? 'Continuer' : creating ? 'Création…' : 'Créer la recette'}
              </button>
            </>
          )}
        </footer>
      </section>
    </PageTransition>
  )
}
