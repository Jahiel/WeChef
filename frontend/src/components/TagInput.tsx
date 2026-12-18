import { useState, type KeyboardEvent } from 'react'

import { cleanTags } from '../lib/recipes'

interface Props {
  id: string
  tags: string[]
  onChange: (tags: string[]) => void
}

/** Chips plus a text box: Enter or a comma adds, Backspace on an empty box removes the last. */
export function TagInput({ id, tags, onChange }: Props) {
  const [draft, setDraft] = useState('')

  const commit = () => {
    const added = cleanTags(draft)
    if (added.length) onChange([...new Set([...tags, ...added])])
    setDraft('')
  }

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter' || event.key === ',') {
      event.preventDefault()
      commit()
    } else if (event.key === 'Backspace' && draft === '' && tags.length) {
      onChange(tags.slice(0, -1))
    }
  }

  return (
    <div className="tags">
      {tags.map((tag) => (
        <span key={tag} className="tag">
          {tag}
          <button type="button" aria-label={`Retirer ${tag}`} onClick={() => onChange(tags.filter((t) => t !== tag))}>
            ✕
          </button>
        </span>
      ))}
      <input
        id={id}
        value={draft}
        placeholder="Ajouter une étiquette"
        enterKeyHint="done"
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={onKeyDown}
        onBlur={commit}
        maxLength={40}
      />
    </div>
  )
}
