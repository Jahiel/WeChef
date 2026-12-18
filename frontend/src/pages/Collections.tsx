import useSWR from 'swr'

import { api, COLLECTIONS_KEY, SYNC_STATUS_KEY, type Collection, type CollectionEdit, type SyncStatus } from '../api'
import { CollectionForm, CollectionRow } from '../components/CollectionRow'
import { PageTransition } from '../components/transitions'

/** The TikTok collections a refresh goes through: list, add, edit, forget, sync one. */
export function Collections() {
  const { data, mutate } = useSWR<Collection[]>(COLLECTIONS_KEY, { suspense: true })
  const collections = data as Collection[] // suspense mode: the data is there once we render
  const { data: sync, mutate: setSync } = useSWR<SyncStatus>(SYNC_STATUS_KEY)

  const replace = (updated: Collection) =>
    mutate(
      collections.map((item) => (item.id === updated.id ? updated : item)),
      { revalidate: false },
    )

  const add = async (edit: CollectionEdit) => {
    const created = await api<Collection>(COLLECTIONS_KEY, { method: 'POST', json: edit })
    await mutate([...collections, created], { revalidate: false })
  }
  const save = async (collection: Collection, edit: CollectionEdit) => {
    const updated = await api<Collection>(`${COLLECTIONS_KEY}/${collection.id}`, { method: 'PUT', json: edit })
    await replace(updated)
  }
  const remove = async (collection: Collection) => {
    await api(`${COLLECTIONS_KEY}/${collection.id}`, { method: 'DELETE' })
    await mutate(
      collections.filter((item) => item.id !== collection.id),
      { revalidate: false },
    )
  }
  const syncOne = async (collection: Collection) => {
    const status = await api<SyncStatus>(`${COLLECTIONS_KEY}/${collection.id}/sync`, { method: 'POST' })
    await setSync(status, { revalidate: false })
  }

  return (
    <PageTransition>
      <section className="collections">
        <header className="page-head">
          <div>
            <h1>Collections TikTok</h1>
            <p className="meta">
              Les collections publiques dont les publications deviennent des recettes à chaque synchronisation. Retirer
              une collection ne supprime aucune recette.
            </p>
          </div>
        </header>

        <section className="panel add-panel" aria-labelledby="add-title">
          <h2 id="add-title">Ajouter une collection</h2>
          <CollectionForm submitLabel="Ajouter" onSubmit={add} />
          <p className="meta">
            Collez le lien de partage d’une collection publique. Le chapitre range ses recettes dans le livre ; sans
            chapitre, les mots-clés du titre décident.
          </p>
        </section>

        {collections.length === 0 ? (
          <div className="empty">
            <h2>Aucune collection</h2>
            <p>Ajoutez-en une pour importer des recettes.</p>
          </div>
        ) : (
          <ul className="collection-list">
            {collections.map((collection) => (
              <CollectionRow
                key={collection.id}
                collection={collection}
                busy={sync?.running ?? false}
                onSync={() => syncOne(collection)}
                onSave={(edit) => save(collection, edit)}
                onRemove={() => remove(collection)}
              />
            ))}
          </ul>
        )}
      </section>
    </PageTransition>
  )
}
