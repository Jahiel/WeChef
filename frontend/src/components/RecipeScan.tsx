import { useEffect, useRef, useState, useTransition, type ChangeEvent, type DragEvent, type FormEvent } from 'react'

import { api, errorText, type Draft } from '../api'
import { shrinkPhoto } from '../lib/photos'
import { rowKey } from '../lib/recipes'

const MAX_PAGES = 6 // MAX_SCAN_PHOTOS in src/wechef/web/app.py
const MAX_TEXT = 20000 // MAX_PASTED_TEXT in src/wechef/web/app.py
const READ_OK = 'Recette lue. Tout reste modifiable ci-dessous.'

interface Page {
  key: number
  photo: Blob
  url: string // object URL of the thumbnail, revoked when the page goes
}

/** Photos of a recipe's pages, in order, read by the server into the wizard's fields, or a
    pasted text. Pages come from the camera, the gallery, or a drop on the zone. The server reads
    them without AI; Gemini reads them only when asked (handwriting). */
export function RecipeScan({ onRead }: { onRead: (draft: Draft) => void }) {
  const camera = useRef<HTMLInputElement>(null)
  const gallery = useRef<HTMLInputElement>(null)
  const [pages, setPages] = useState<Page[]>([])
  const [dragging, setDragging] = useState(false)
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null)
  const [tried, setTried] = useState(false) // a first reading ran: offer Gemini for handwriting
  const [pasting, setPasting] = useState(false)
  const [pasted, setPasted] = useState('')
  const [reading, startRead] = useTransition()

  const urls = useRef(new Set<string>()) // every thumbnail URL still alive
  useEffect(() => {
    const alive = urls.current
    return () => alive.forEach((url) => URL.revokeObjectURL(url))
  }, [])

  const addFiles = async (files: File[]) => {
    const images = files.filter((file) => file.type.startsWith('image/'))
    const photos = await Promise.all(images.map(shrinkPhoto))
    const added = photos.map((photo) => ({ key: rowKey(), photo, url: URL.createObjectURL(photo) }))
    added.forEach((page) => urls.current.add(page.url))
    setPages((current) => [...current, ...added].slice(0, MAX_PAGES))
    setMessage(null)
  }

  const pickFiles = (event: ChangeEvent<HTMLInputElement>) => {
    const files = [...(event.target.files ?? [])]
    event.target.value = ''
    addFiles(files)
  }

  const drop = (event: DragEvent) => {
    event.preventDefault()
    setDragging(false)
    if (!reading) addFiles([...event.dataTransfer.files])
  }

  const remove = (page: Page) => {
    URL.revokeObjectURL(page.url)
    urls.current.delete(page.url)
    setPages((current) => current.filter((other) => other.key !== page.key))
  }

  const send = (request: () => Promise<Draft>) =>
    startRead(async () => {
      try {
        onRead(await request())
        setMessage({ ok: true, text: READ_OK })
      } catch (error) {
        setMessage({ ok: false, text: errorText(error) })
      }
    })

  const read = (path: string) =>
    send(() => {
      const form = new FormData()
      pages.forEach((page, index) => form.append('files', page.photo, `page${index + 1}.jpg`))
      setTried(true)
      return api<Draft>(path, { method: 'POST', form })
    })

  const readText = (event: FormEvent) => {
    event.preventDefault()
    send(() => api<Draft>('/api/recipes/parse-text', { method: 'POST', json: { text: pasted } }))
  }

  const full = pages.length >= MAX_PAGES
  return (
    <section
      className={dragging ? 'scan dragging' : 'scan'}
      aria-labelledby="scan-title"
      onDragOver={(event) => {
        event.preventDefault()
        setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={drop}
    >
      <h2 id="scan-title">Scannez les pages du livre</h2>
      <p className="meta">
        Une photo par page, bien à plat et éclairée, ou glissez les photos ici. Le serveur lit le titre, les
        ingrédients et les étapes, sans IA ; Gemini ne lit les photos que si vous le demandez. JPG, PNG ou WebP ·
        jusqu’à {MAX_PAGES} pages.
      </p>
      {pages.length > 0 ? (
        <ol className="scan-pages">
          {pages.map((page, index) => (
            <li key={page.key}>
              <img src={page.url} alt={`Page ${index + 1}`} />
              <span className="meta">Page {index + 1}</span>
              <button type="button" className="icon" aria-label={`Retirer la page ${index + 1}`} onClick={() => remove(page)} disabled={reading}>
                ✕
              </button>
            </li>
          ))}
        </ol>
      ) : null}
      <div className="scan-actions">
        <button type="button" onClick={() => camera.current?.click()} disabled={reading || full}>
          {pages.length === 0 ? 'Photographier une page' : `Photographier la page ${pages.length + 1}`}
        </button>
        <button type="button" className="ghost" onClick={() => gallery.current?.click()} disabled={reading || full}>
          Choisir des photos
        </button>
        {/* capture opens the camera on a phone; the second input picks several pages from the gallery. */}
        <input ref={camera} type="file" accept="image/*" capture="environment" hidden onChange={pickFiles} />
        <input ref={gallery} type="file" accept="image/*" multiple hidden onChange={pickFiles} />
        {pages.length > 0 ? (
          <button type="button" className="primary" onClick={() => read('/api/recipes/scan')} disabled={reading}>
            {reading ? 'Lecture…' : pages.length === 1 ? 'Lire la recette' : `Lire les ${pages.length} pages`}
          </button>
        ) : null}
        {pages.length > 0 && tried ? (
          <button type="button" className="ghost" onClick={() => read('/api/recipes/scan/gemini')} disabled={reading}>
            Lire avec Gemini
          </button>
        ) : null}
        <button type="button" className="ghost" aria-expanded={pasting} onClick={() => setPasting(!pasting)} disabled={reading}>
          Coller un texte
        </button>
      </div>
      {pages.length > 0 && tried ? (
        <p className="meta">Recette écrite à la main ou mal lue ? « Lire avec Gemini » envoie les photos à Gemini.</p>
      ) : null}
      {pasting ? (
        <form className="scan-paste" onSubmit={readText}>
          <label className="field">
            <span>Texte de la recette</span>
            <textarea
              rows={6}
              maxLength={MAX_TEXT}
              required
              value={pasted}
              onChange={(e) => setPasted(e.target.value)}
              placeholder="Copié d’un site, ou reconnu par l’appareil photo du téléphone…"
            />
          </label>
          <button type="submit" disabled={reading}>
            Lire le texte
          </button>
        </form>
      ) : null}
      <p role="status" className={message ? (message.ok ? 'msg ok' : 'msg error') : 'msg'}>
        {reading ? 'Lecture en cours, cela peut prendre une minute…' : message?.text}
      </p>
    </section>
  )
}
