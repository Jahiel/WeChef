import { useState, useTransition } from 'react'

import { errorText, request } from '../api'
import { BookIcon } from './icons'

/** Builds the PDF on the server (a few seconds) and hands it to the browser as a download.
    `tab`: the phone tab bar's "Livre" item instead of the page button. */
export function BookDownload({ tab = false }: { tab?: boolean }) {
  const [building, start] = useTransition()
  const [error, setError] = useState<string | null>(null)

  const download = () =>
    start(async () => {
      try {
        const blob = await (await request('/api/book.pdf')).blob()
        const url = URL.createObjectURL(blob)
        const anchor = Object.assign(document.createElement('a'), { href: url, download: 'livre.pdf' })
        anchor.click()
        URL.revokeObjectURL(url)
        setError(null)
      } catch (failure) {
        setError(errorText(failure))
      }
    })

  const message = error ? (
    <span className="msg error" role="alert">
      {error}
    </span>
  ) : null

  if (tab) {
    return (
      <>
        <button type="button" className="nav-item" onClick={download} disabled={building} aria-label={building ? 'Construction du livre…' : 'Télécharger le livre (PDF)'}>
          <BookIcon />
          {building ? 'Livre…' : 'Livre'}
        </button>
        {message}
      </>
    )
  }
  return (
    <div className="book">
      {message}
      <button type="button" className="primary" onClick={download} disabled={building}>
        {building ? 'Construction du livre…' : 'Télécharger le livre (PDF)'}
      </button>
    </div>
  )
}
