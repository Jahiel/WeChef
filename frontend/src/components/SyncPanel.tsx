import { useEffect, useState, useTransition } from 'react'
import useSWR, { useSWRConfig } from 'swr'

import { api, COLLECTIONS_KEY, errorText, SYNC_STATUS_KEY, type Collection, type SyncStatus } from '../api'
import { ago } from '../lib/collections'
import { Link } from '../router'

function useSync() {
  return useSWR<SyncStatus>(SYNC_STATUS_KEY, {
    refreshInterval: (status) => (status?.running ? 2000 : 0),
  })
}

function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`
}

/** Mounted once in the shell: polls the sync status and keeps recipes and collections current. */
export function useSyncWatch() {
  const { data: sync } = useSync()
  const { mutate } = useSWRConfig()
  const running = sync?.running ?? false
  const done = sync?.snapshot?.done ?? 0
  useEffect(() => {
    // Recipes land one by one while the sync runs: keep the list current.
    if (running || done) mutate('/api/recipes')
  }, [running, done, mutate])
  useEffect(() => {
    // A finished run has stamped the collections' last sync time.
    if (!running) mutate(COLLECTIONS_KEY)
  }, [running, mutate])
}

/** The list page's sync card: state, the "Synchroniser" button, then what the last run did. */
export function SyncCard() {
  const { data: sync, mutate: setSync } = useSync()
  const { data: collections } = useSWR<Collection[]>(COLLECTIONS_KEY)
  const [error, setError] = useState<string | null>(null)
  const [pending, start] = useTransition()

  const refresh = () =>
    start(async () => {
      try {
        const status = await api<SyncStatus>('/api/sync', { method: 'POST' })
        setSync(status, { revalidate: false })
        setError(null)
      } catch (failure) {
        setError(errorText(failure))
      }
    })

  const count = collections?.length ?? 0
  const lastSync = (collections ?? []).reduce<string | null>(
    (latest, c) => (c.last_synced_at && (!latest || c.last_synced_at > latest) ? c.last_synced_at : latest),
    null,
  )
  const when = ago(lastSync)
  const running = sync?.running ?? false
  const snapshot = sync?.snapshot

  return (
    <section className="panel sync-card" aria-label="Synchronisation TikTok">
      <div className="sync-head">
        <div className="sync-state" role="status">
          {running ? (
            <>
              <strong>
                <span className="sync-dot running" aria-hidden="true" />
                {snapshot ? `Synchronisation ${snapshot.done} / ${snapshot.total}` : 'Lecture des collections…'}
              </strong>
              {snapshot ? <progress value={snapshot.done} max={snapshot.total} aria-label="Avancement" /> : null}
            </>
          ) : count === 0 ? (
            <>
              <strong>
                <span className="sync-dot idle" aria-hidden="true" />
                Aucune collection TikTok
              </strong>
              <span className="meta">Ajoutez une collection publique pour importer ses recettes.</span>
            </>
          ) : (
            <>
              <strong>
                <span className={when ? 'sync-dot' : 'sync-dot idle'} aria-hidden="true" />
                {when ? `Synchronisé ${when}` : 'Jamais synchronisé'}
              </strong>
              <span className="meta">{plural(count, 'collection TikTok', 'collections TikTok')}</span>
            </>
          )}
        </div>
        <div className="sync-actions">
          <Link to="/collections" type="nav-forward" className="button ghost">
            {count === 0 ? 'Ajouter une collection' : 'Gérer les collections'}
          </Link>
          {count > 0 ? (
            <button type="button" onClick={refresh} disabled={pending || running}>
              {pending ? 'Synchro…' : 'Synchroniser'}
            </button>
          ) : null}
        </div>
      </div>
      {error ? (
        <p className="msg error" role="alert">
          {error}
        </p>
      ) : null}
      {sync && !running ? <SyncReport sync={sync} /> : null}
    </section>
  )
}

/** What the last sync did, only when there is something to say. */
function SyncReport({ sync }: { sync: SyncStatus }) {
  const { snapshot, error, failures } = sync
  if (!snapshot && !error) return null
  return (
    <>
      {error ? <p className="msg error">Échec{' '}: {error}</p> : null}
      {snapshot ? (
        <p className="report">
          {plural(snapshot.counts.imported, 'recette importée', 'recettes importées')} à vérifier,{' '}
          {plural(snapshot.counts.failed, 'échec', 'échecs')}.
        </p>
      ) : null}
      {failures.length > 0 ? (
        <ul className="failures">
          {failures.map((failure) => (
            <li key={failure.url}>
              <a href={failure.url} rel="noopener noreferrer" target="_blank">
                {failure.post_id ?? failure.url}
              </a>{' '}
              : {failure.message}
            </li>
          ))}
        </ul>
      ) : null}
    </>
  )
}
