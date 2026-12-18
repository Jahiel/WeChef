import { CATEGORIES, type Category } from '../api'
import { move, rowKey, type IngredientRow, type RecipeForm, type StepRow } from '../lib/recipes'

export type UpdateField = <K extends keyof RecipeForm>(field: K, value: RecipeForm[K]) => void

/** The recipe's title: a textarea so long titles wrap on a phone, kept to one line of text. */
export function TitleField({ form, update }: { form: RecipeForm; update: UpdateField }) {
  return (
    <div className="field title-field">
      <label htmlFor="recipe-title">Titre</label>
      <textarea
        id="recipe-title"
        className="title-input"
        rows={1}
        value={form.title}
        onChange={(e) => update('title', e.target.value.replace(/\s*\n\s*/g, ' '))}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            e.preventDefault()
            e.currentTarget.form?.requestSubmit()
          }
        }}
        required
        maxLength={120}
      />
    </div>
  )
}

/** Category, servings and times. */
export function HeadFields({ form, update }: { form: RecipeForm; update: UpdateField }) {
  return (
    <div className="head-fields">
      <label className="field">
        <span>Catégorie</span>
        <select value={form.category} onChange={(e) => update('category', e.target.value as Category)}>
          {CATEGORIES.map((category) => (
            <option key={category.value} value={category.value}>
              {category.label}
            </option>
          ))}
        </select>
      </label>
      <label className="field">
        <span>Personnes</span>
        <input type="number" inputMode="numeric" min={1} max={100} value={form.servings} onChange={(e) => update('servings', e.target.value)} />
      </label>
      <label className="field">
        <span>Préparation (min)</span>
        <input type="number" inputMode="numeric" min={0} value={form.prep_time_min} onChange={(e) => update('prep_time_min', e.target.value)} />
      </label>
      <label className="field">
        <span>Cuisson (min)</span>
        <input type="number" inputMode="numeric" min={0} value={form.cook_time_min} onChange={(e) => update('cook_time_min', e.target.value)} />
      </label>
    </div>
  )
}

/** Free text for tips and variants, typed by hand; printed in the book under the steps. */
export function NotesField({ value, onChange }: { value: string; onChange: (notes: string) => void }) {
  return (
    <section className="notes-field">
      <div className="section-head">
        <h2 id="notes-title">Notes et astuces</h2>
      </div>
      <textarea
        className="notes"
        aria-labelledby="notes-title"
        rows={4}
        maxLength={2000}
        placeholder="Astuces, variantes, conservation…"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </section>
  )
}

interface ControlsProps {
  index: number
  count: number
  what: string
  onMove: (to: number) => void
  onRemove: () => void
}

/** Move buttons appear while the row has focus (or under the pointer); removing is always there. */
function RowControls({ index, count, what, onMove, onRemove }: ControlsProps) {
  return (
    <span className="row-controls">
      <span className="row-move">
        <button type="button" className="icon" aria-label={`Monter ${what}`} disabled={index === 0} onClick={() => onMove(index - 1)}>
          ↑
        </button>
        <button type="button" className="icon" aria-label={`Descendre ${what}`} disabled={index === count - 1} onClick={() => onMove(index + 1)}>
          ↓
        </button>
      </span>
      <button type="button" className="icon" aria-label={`Supprimer ${what}`} onClick={onRemove}>
        ✕
      </button>
    </span>
  )
}

function SectionHead({ id, title, count, aside }: { id: string; title: string; count: number; aside?: string }) {
  return (
    <div className="section-head">
      <h2 id={id}>
        {title} · {count}
      </h2>
      {aside ? <span className="meta">{aside}</span> : null}
    </div>
  )
}

export function IngredientRows({ rows, servings, onChange }: { rows: IngredientRow[]; servings?: string; onChange: (rows: IngredientRow[]) => void }) {
  const edit = (index: number, patch: Partial<IngredientRow>) =>
    onChange(rows.map((row, i) => (i === index ? { ...row, ...patch } : row)))
  return (
    <section aria-labelledby="ingredients-title">
      <SectionHead id="ingredients-title" title="Ingrédients" count={rows.length} aside={servings ? `pour ${servings}` : undefined} />
      <ul className="rows">
        {rows.map((row, index) => (
          <li key={row.key} className="row">
            <span className="row-fields">
              <input className="cell short" placeholder="Qté" maxLength={30} aria-label="Quantité" value={row.quantity} onChange={(e) => edit(index, { quantity: e.target.value })} />
              <input className="cell short" placeholder="Unité" maxLength={30} aria-label="Unité" value={row.unit} onChange={(e) => edit(index, { unit: e.target.value })} />
              <input className="cell grow" placeholder="Ingrédient" maxLength={120} aria-label="Ingrédient" value={row.name} onChange={(e) => edit(index, { name: e.target.value })} />
            </span>
            <RowControls
              index={index}
              count={rows.length}
              what={row.name.trim() || `l’ingrédient ${index + 1}`}
              onMove={(to) => onChange(move(rows, index, to))}
              onRemove={() => onChange(rows.filter((_, i) => i !== index))}
            />
          </li>
        ))}
      </ul>
      <button type="button" className="add" onClick={() => onChange([...rows, { key: rowKey(), name: '', quantity: '', unit: '' }])}>
        + Ajouter un ingrédient
      </button>
    </section>
  )
}

export function StepRows({ rows, onChange }: { rows: StepRow[]; onChange: (rows: StepRow[]) => void }) {
  const edit = (index: number, text: string) => onChange(rows.map((row, i) => (i === index ? { ...row, text } : row)))
  return (
    <section aria-labelledby="steps-title">
      <SectionHead id="steps-title" title="Étapes" count={rows.length} />
      <ol className="rows steps">
        {rows.map((row, index) => (
          <li key={row.key} className="row">
            <span className="row-fields">
              <textarea className="cell grow" rows={2} maxLength={2000} aria-label={`Étape ${index + 1}`} value={row.text} onChange={(e) => edit(index, e.target.value)} />
            </span>
            <RowControls
              index={index}
              count={rows.length}
              what={`l’étape ${index + 1}`}
              onMove={(to) => onChange(move(rows, index, to))}
              onRemove={() => onChange(rows.filter((_, i) => i !== index))}
            />
          </li>
        ))}
      </ol>
      <button type="button" className="add" onClick={() => onChange([...rows, { key: rowKey(), text: '' }])}>
        + Ajouter une étape
      </button>
    </section>
  )
}
