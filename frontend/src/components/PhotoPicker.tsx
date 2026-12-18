import { useRef, useState, useTransition, ViewTransition, type ChangeEvent, type FormEvent } from 'react'

import { api, errorText, fileUrl, type Recipe } from '../api'

interface Props {
  recipe: Recipe
  onChange: (updated: Recipe) => void
}

/** The recipe's photo; "Changer la photo" opens a sheet with the post's frames, an upload and a link. */
export function PhotoPicker({ recipe, onChange }: Props) {
  const sheet = useRef<HTMLDialogElement>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const [link, setLink] = useState('')
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null)
  const [sheetOpen, setSheetOpen] = useState(false)
  const [pending, start] = useTransition()

  const apply = (promise: Promise<Recipe>, done: string) =>
    start(async () => {
      try {
        onChange(await promise)
        setMessage({ ok: true, text: done })
        setLink('')
        sheet.current?.close()
      } catch (error) {
        setMessage({ ok: false, text: errorText(error) })
      }
    })

  const pick = (frame: string) =>
    apply(api(`/api/recipes/${recipe.id}/photo`, { method: 'POST', json: { frame } }), 'Photo choisie.')

  const submitLink = (event: FormEvent) => {
    event.preventDefault()
    apply(api(`/api/recipes/${recipe.id}/photo/link`, { method: 'POST', json: { url: link.trim() } }), 'Photo enregistrée.')
  }

  const upload = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    const form = new FormData()
    form.append('file', file)
    apply(api(`/api/recipes/${recipe.id}/photo/upload`, { method: 'POST', form }), 'Photo enregistrée.')
  }

  const open = () => {
    setMessage(null)
    sheet.current?.showModal()
    setSheetOpen(true)
  }

  const status = (
    <span role="status" className={message ? (message.ok ? 'msg ok' : 'msg error') : 'msg'}>
      {pending ? 'Envoi…' : message?.text}
    </span>
  )

  return (
    <section className="photo" aria-label="Photo du plat">
      <div className="photo-frame">
        <ViewTransition name={`photo-${recipe.id}`} share="morph">
          {recipe.photo_url ? (
            <img className="photo-current" src={recipe.photo_url} alt={`Photo de ${recipe.title}`} />
          ) : (
            <span className="photo-initial" aria-hidden="true">
              {recipe.title.trim().charAt(0).toUpperCase()}
            </span>
          )}
        </ViewTransition>
        <button type="button" className="photo-change" onClick={open}>
          {recipe.photo_url ? 'Changer la photo' : 'Choisir une photo'}
        </button>
      </div>
      {sheetOpen ? null : status}

      <dialog ref={sheet} className="sheet" aria-labelledby={`photo-sheet-${recipe.id}`} onClose={() => setSheetOpen(false)}>
        <header className="sheet-head">
          <h2 id={`photo-sheet-${recipe.id}`}>Photo de la recette</h2>
          <button type="button" className="icon" aria-label="Fermer" onClick={() => sheet.current?.close()}>
            ✕
          </button>
        </header>
        {recipe.frames.length > 0 ? (
          <ul className="thumbs" aria-label="Images de la publication">
            {recipe.frames.map((frame, index) => (
              <li key={frame}>
                <button type="button" onClick={() => pick(frame)} disabled={pending} aria-label={`Choisir l’image ${index + 1}`}>
                  <img src={fileUrl(recipe.id, frame)} alt="" loading="lazy" />
                </button>
              </li>
            ))}
          </ul>
        ) : null}
        <button type="button" onClick={() => fileInput.current?.click()} disabled={pending}>
          Envoyer une photo
        </button>
        <input ref={fileInput} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={upload} />
        <form className="photo-link" onSubmit={submitLink}>
          <input
            type="url"
            required
            spellCheck={false}
            value={link}
            onChange={(e) => setLink(e.target.value)}
            placeholder="https://… (lien d’une image)"
            aria-label="Coller un lien"
          />
          <button type="submit" disabled={pending}>
            Utiliser ce lien
          </button>
        </form>
        {sheetOpen ? status : null}
      </dialog>
    </section>
  )
}
