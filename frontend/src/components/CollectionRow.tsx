import { useState, useTransition, type FormEvent } from 'react'

import { CATEGORIES, categoryLabel, errorText, type Category, type Collection, type CollectionEdit } from '../api'
import { collectionHandle, lastSyncText } from '../lib/collections'
import { PencilIcon, TrashIcon } from './icons'

interface Props {
  collection: Collection
  busy: boolean // a sync is running: no second one until it ends
  onSync: () => Promise<void>
  onSave: (edit: CollectionEdit) => Promise<void>
  onRemove: () => Promise<void>
}

/** One collection: name, handle, last sync, and the sync / edit / remove actions. */
export function CollectionRow({ collection, busy, onSync, onSave, onRemove }: Props) {
  const [editing, setEditing] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [pending, start] = useTransition()

  const run = (action: () => Promise<void>, after?: () => void) =>
    start(async () => {
      try {
        await action()
        setError(null)
        after?.()
      } catch (failure) {
        setError(errorText(failure))
      }
    })

  if (editing) {
    return (
      <li className="collection">
        <CollectionForm
          initial={collection}
          submitLabel="Enregistrer"
          onSubmit={(edit) => onSave(edit).then(() => setEditing(false))}
          onCancel={() => setEditing(false)}
        />
      </li>
    )
  }

  return (
    <li className="collection">
      <div className="collection-main">
        <h2>{collection.name}</h2>
        <p className="collection-sub">
          <a href={collection.url} rel="noopener noreferrer" target="_blank">
            {collectionHandle(collection.url) ?? 'Voir sur TikTok'}
          </a>
          <span>{lastSyncText(collection.last_synced_at)}</span>
          <span>{collection.category ? `Chapitre ${categoryLabel(collection.category)}` : 'Chapitre selon les mots-clés'}</span>
        </p>
      </div>
      <div className="collection-actions">
        <button type="button" onClick={() => run(onSync)} disabled={pending || busy}>
          {pending ? 'Synchro…' : 'Synchroniser'}
        </button>
        <button type="button" className="icon" aria-label={`Modifier ${collection.name}`} onClick={() => setEditing(true)} disabled={busy}>
          <PencilIcon />
        </button>
        <button type="button" className="icon" aria-label={`Retirer ${collection.name}`} onClick={() => setConfirming(true)} disabled={busy}>
          <TrashIcon />
        </button>
      </div>
      {confirming ? (
        <div className="confirm">
          <span>Retirer « {collection.name} » de la synchronisation ? Ses recettes restent.</span>
          <button type="button" onClick={() => setConfirming(false)} disabled={pending}>
            Annuler
          </button>
          <button type="button" className="danger-fill" onClick={() => run(onRemove)} disabled={pending}>
            {pending ? 'Retrait…' : 'Retirer'}
          </button>
        </div>
      ) : null}
      {error ? (
        <p className="msg error" role="alert">
          {error}
        </p>
      ) : null}
    </li>
  )
}

interface FormProps {
  initial?: Pick<Collection, 'name' | 'url' | 'category'>
  submitLabel: string
  onSubmit: (edit: CollectionEdit) => Promise<void>
  onCancel?: () => void
}

/** URL, name (optional, the URL's slug otherwise) and book chapter (optional, keywords
    otherwise); used to add and to edit a collection. */
export function CollectionForm({ initial, submitLabel, onSubmit, onCancel }: FormProps) {
  const [name, setName] = useState(initial?.name ?? '')
  const [url, setUrl] = useState(initial?.url ?? '')
  const [category, setCategory] = useState<Category | ''>(initial?.category ?? '')
  const [error, setError] = useState<string | null>(null)
  const [pending, start] = useTransition()

  const submit = (event: FormEvent) => {
    event.preventDefault()
    start(async () => {
      try {
        await onSubmit({ name: name.trim() || null, url: url.trim(), category: category || null })
        setError(null)
        if (!initial) {
          setName('')
          setUrl('')
          setCategory('')
        }
      } catch (failure) {
        setError(errorText(failure))
      }
    })
  }

  return (
    <form className="collection-form" onSubmit={submit}>
      <input
        type="url"
        autoComplete="url"
        spellCheck={false}
        required
        value={url}
        onChange={(e) => setUrl(e.target.value)}
        placeholder="https://www.tiktok.com/@pseudo/collection/nom-123…"
        aria-label="URL de la collection TikTok"
        aria-invalid={error ? true : undefined}
      />
      <input
        type="text"
        maxLength={120}
        value={name}
        onChange={(e) => setName(e.target.value)}
        placeholder="Nom (facultatif)"
        aria-label="Nom de la collection"
      />
      <select value={category} onChange={(e) => setCategory(e.target.value as Category | '')} aria-label="Chapitre du livre">
        <option value="">Selon les mots-clés</option>
        {CATEGORIES.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
      <button type="submit" className="primary" disabled={pending}>
        {pending ? 'Enregistrement…' : submitLabel}
      </button>
      {onCancel ? (
        <button type="button" onClick={onCancel} disabled={pending}>
          Annuler
        </button>
      ) : null}
      {error ? (
        <span className="msg error" role="alert">
          {error}
        </span>
      ) : null}
    </form>
  )
}
