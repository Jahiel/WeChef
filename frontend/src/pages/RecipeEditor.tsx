import { Fragment, useEffect, useMemo, useState, useTransition, type FormEvent } from 'react'
import useSWR, { useSWRConfig } from 'swr'

import { api, errorText, type Draft, type Recipe, type Sources } from '../api'
import { BackIcon } from '../components/icons'
import { PhotoPicker } from '../components/PhotoPicker'
import { HeadFields, IngredientRows, NotesField, StepRows, TitleField, type UpdateField } from '../components/RecipeFields'
import { TagInput } from '../components/TagInput'
import { PageTransition } from '../components/transitions'
import { completeForm, missingParts, sameForm, saveErrorText, similarRecipes, toForm, toPayload, type RecipeForm } from '../lib/recipes'
import { Link, useRouter } from '../router'
import { RECIPES_KEY } from './RecipeList'

interface Status {
  ok: boolean
  text: string
}

const VERIFY_HINTS: Record<Recipe['kind'], string> = {
  video: 'Importée d’une vidéo TikTok. Comparez avec les textes d’origine, puis activez.',
  photo: 'Importée d’un diaporama TikTok. Comparez avec les textes d’origine, puis activez.',
  manual: 'Relisez la recette, puis activez.',
}

interface Completion {
  draft: Draft
  changed: number // items the server cleared or dropped: absent from the source texts
}

export function RecipeEditor({ id, query }: { id: string; query: string }) {
  const key = `${RECIPES_KEY}/${id}`
  const { data, mutate: setRecipe } = useSWR<Recipe>(key, { suspense: true })
  const recipe = data as Recipe // suspense mode: the data is there once we render
  const { mutate } = useSWRConfig()
  const { data: all } = useSWR<Recipe[]>(RECIPES_KEY) // usually cached by the list page
  const similar = useMemo(() => (all ? (similarRecipes(all).get(recipe.id) ?? []) : []), [all, recipe.id])
  const { data: sources } = useSWR<Sources>(recipe.kind === 'manual' ? null : `${key}/sources`)
  const language = sources?.language ?? null
  const { navigate } = useRouter()
  const [form, setForm] = useState(() => toForm(recipe))
  const [saved, setSaved] = useState(form)
  const [status, setStatus] = useState<Status | null>(null)
  const [saving, startSave] = useTransition()
  const dirty = !sameForm(form, saved)
  const back = query ? `/?${query}` : '/'

  useEffect(() => {
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const update: UpdateField = (field, value) => setForm((current) => ({ ...current, [field]: value }))

  const save = (event: FormEvent) => {
    event.preventDefault()
    startSave(async () => {
      try {
        const updated = await api<Recipe>(key, { method: 'PUT', json: toPayload(form) })
        await setRecipe(updated, { revalidate: false })
        mutate(RECIPES_KEY)
        const normalized = toForm(updated) // what the server kept: tags cleaned, blank steps dropped
        setForm(normalized)
        setSaved(normalized)
        setStatus({ ok: true, text: 'Enregistré.' })
      } catch (error) {
        setStatus({ ok: false, text: saveErrorText(error) })
      }
    })
  }

  const photoChanged = (updated: Recipe) => {
    setRecipe(updated, { revalidate: false })
    mutate(RECIPES_KEY)
  }

  // A text in another language is translated: the draft replaces it rather than filling gaps.
  const completed = (draft: Draft) =>
    setForm((current) => completeForm(current, draft, Boolean(language && language !== 'fr')))

  const remove = async () => {
    await api(key, { method: 'DELETE' })
    mutate(RECIPES_KEY)
    navigate(back, 'nav-back')
  }

  const statusText = saving ? 'Enregistrement…' : status && !(status.ok && dirty) ? status.text : dirty ? 'Modifications non enregistrées' : ''
  const statusClass = status && !status.ok && !dirty ? 'save-status error' : 'save-status'
  const saveButton = (
    <button type="submit" form="recipe-form" className="primary" disabled={saving}>
      Enregistrer
    </button>
  )

  return (
    <PageTransition>
      <article className="editor">
        <header className="editor-bar">
          <nav className="crumbs" aria-label="Fil d’Ariane">
            <Link to={back} type="nav-back">
              <BackIcon />
              Recettes
            </Link>
            <span className="crumb-sep" aria-hidden="true">
              /
            </span>
            <span className="crumb-title">{form.title || recipe.title}</span>
          </nav>
          <span role="status" className={statusClass}>
            {statusText}
          </span>
          {saveButton}
        </header>

        {similar.length > 0 ? (
          <p className="similar">
            Ressemble à{' '}:{' '}
            {similar.map((other, index) => (
              <Fragment key={other.id}>
                {index > 0 ? ', ' : ''}
                <Link to={`/recipes/${other.id}${query ? `?${query}` : ''}`} type="nav-forward">
                  {other.title}
                </Link>
              </Fragment>
            ))}
          </p>
        ) : null}

        <div className="editor-grid">
          <aside className="editor-aside">
            <PhotoPicker recipe={recipe} onChange={photoChanged} />
            <VerifyPanel form={form} kind={recipe.kind} missing={missingParts(form, language)} update={update} />
            <HeadFields form={form} update={update} />
            <div className="field tags-field">
              {/* Explicit target: the chips' remove buttons must not catch label clicks. */}
              <label htmlFor="tags-input">Étiquettes</label>
              <TagInput id="tags-input" tags={form.tags} onChange={(tags) => update('tags', tags)} />
            </div>
            {recipe.source_url?.startsWith('https://') || recipe.creator ? (
              <p className="source meta">
                {recipe.source_url?.startsWith('https://') ? (
                  <a href={recipe.source_url} rel="noopener noreferrer" target="_blank">
                    Voir sur TikTok
                  </a>
                ) : null}
                {recipe.creator ? <span>Recette de {recipe.creator}</span> : null}
              </p>
            ) : null}
          </aside>

          <div className="editor-main">
            <form id="recipe-form" onSubmit={save}>
              <TitleField form={form} update={update} />
              <div className="columns">
                <IngredientRows rows={form.ingredients} servings={form.servings} onChange={(rows) => update('ingredients', rows)} />
                <StepRows rows={form.steps} onChange={(rows) => update('steps', rows)} />
              </div>
              <NotesField value={form.notes} onChange={(notes) => update('notes', notes)} />
            </form>
            {sources ? <SourcesPanel draftUrl={`${key}/draft`} sources={sources} onDraft={completed} /> : null}
            <DeleteRecipe imported={recipe.kind !== 'manual'} onConfirm={remove} />
          </div>
        </div>

        <div className="savebar">
          <span role="status" className={statusClass}>
            {statusText}
          </span>
          {saveButton}
        </div>
      </article>
    </PageTransition>
  )
}

interface VerifyProps {
  form: RecipeForm
  kind: Recipe['kind']
  missing: string[] // what the draft still lacks, from missingParts
  update: UpdateField
}

/** "Recette vérifiée" and "Dans le livre": saved with the form, like every other field. */
function VerifyPanel({ form, kind, missing, update }: VerifyProps) {
  return (
    <section className={form.reviewed ? 'verify done' : 'verify'} aria-label="Vérification">
      <label className="switch">
        <input type="checkbox" role="switch" checked={form.reviewed} onChange={(e) => update('reviewed', e.target.checked)} />
        Recette vérifiée
      </label>
      {form.reviewed ? null : <p>{VERIFY_HINTS[kind]}</p>}
      {form.reviewed || missing.length === 0 ? null : <p className="missing">À faire : {missing.join(', ')}.</p>}
      <label className="switch book-switch">
        <input type="checkbox" role="switch" checked={form.in_book} onChange={(e) => update('in_book', e.target.checked)} />
        Dans le livre
      </label>
    </section>
  )
}

const SOURCE_LABELS: ReadonlyArray<['caption' | 'subtitles' | 'image_text', string]> = [
  ['caption', 'Description'],
  ['subtitles', 'Transcription de la vidéo'],
  ['image_text', 'Texte des images'],
]

function changedText(changed: number): string {
  if (changed === 0) return ''
  return changed === 1
    ? ' 1 élément écarté : absent des textes d’origine.'
    : ` ${changed} éléments écartés : absents des textes d’origine.`
}

/** The texts an imported recipe was read from, and the Gemini backup that structures them.
    Gemini's proposal fills the form only: nothing is saved until "Enregistrer". */
function SourcesPanel({ draftUrl, sources, onDraft }: { draftUrl: string; sources: Sources; onDraft: (draft: Draft) => void }) {
  const [done, setDone] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [running, start] = useTransition()
  const texts = SOURCE_LABELS.filter(([field]) => sources[field].trim())

  const complete = () =>
    start(async () => {
      try {
        const { draft, changed } = await api<Completion>(draftUrl, { method: 'POST' })
        onDraft(draft)
        setDone(`Proposition ajoutée : relisez puis enregistrez.${changedText(changed)}`)
        setError(null)
      } catch (failure) {
        setDone(null)
        setError(errorText(failure))
      }
    })

  return (
    <section className="origin" aria-labelledby="origin-title">
      <div className="section-head">
        <h2 id="origin-title">Textes d’origine</h2>
      </div>
      {texts.length === 0 ? (
        <p className="meta">Aucun texte d’origine : publication sans texte, ou importée avant leur enregistrement.</p>
      ) : (
        <details>
          <summary>Afficher les textes lus sur la publication</summary>
          {texts.map(([field, label]) => (
            <div key={field} className="origin-text">
              <h3>{label}</h3>
              <p>{sources[field]}</p>
            </div>
          ))}
        </details>
      )}
      <div className="origin-actions">
        <button type="button" onClick={complete} disabled={running || texts.length === 0}>
          {running ? 'Gemini lit les textes…' : 'Compléter avec Gemini'}
        </button>
        <span role="status" className="msg ok">
          {done}
        </span>
        <span role="alert" className="msg error">
          {error}
        </span>
      </div>
      <p className="meta">Pour une recette dite à voix haute ou écrite dans une autre langue. Gemini ne voit que ces textes.</p>
    </section>
  )
}

function DeleteRecipe({ imported, onConfirm }: { imported: boolean; onConfirm: () => Promise<void> }) {
  const [confirming, setConfirming] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [deleting, start] = useTransition()
  const confirm = () =>
    start(async () => {
      try {
        await onConfirm()
      } catch (failure) {
        setError(errorText(failure))
      }
    })
  return (
    <div className="danger-zone">
      {confirming ? (
        <>
          <span>Supprimer cette recette ?{imported ? ' Elle ne sera plus importée.' : ''}</span>
          <button type="button" className="danger-fill" onClick={confirm} disabled={deleting}>
            {deleting ? 'Suppression…' : 'Oui, supprimer'}
          </button>
          <button type="button" onClick={() => setConfirming(false)} disabled={deleting}>
            Annuler
          </button>
        </>
      ) : (
        <button type="button" className="danger" onClick={() => setConfirming(true)}>
          Supprimer la recette
        </button>
      )}
      {error ? (
        <span className="msg error" role="alert">
          {error}
        </span>
      ) : null}
    </div>
  )
}
