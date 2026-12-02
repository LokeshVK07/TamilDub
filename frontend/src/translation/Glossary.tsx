import { Pencil, Plus, Trash2 } from 'lucide-react'
import { useCallback, useState } from 'react'
import { messageOf } from '../api'
import { useResource } from '../hooks'
import { Confirm, Loading, Notice } from '../ui'
import { translations } from './api'
import type { GlossaryInput, GlossaryTerm } from './api'

const empty: GlossaryInput = { english: '', tamil: '', pronunciation: '', notes: '', locked: true }

export function Glossary({ projectId, onChange }: { projectId: string; onChange: () => void }) {
  const load = useCallback((signal: AbortSignal) => translations.glossary(projectId, signal), [projectId])
  const { data, error, loading, refresh } = useResource(load)
  const [form, setForm] = useState<GlossaryInput>(empty)
  const [editing, setEditing] = useState<GlossaryTerm>()
  const [removing, setRemoving] = useState<GlossaryTerm>()
  const [open, setOpen] = useState(false)
  const [pending, setPending] = useState(false)
  const [failure, setFailure] = useState('')
  function update<K extends keyof GlossaryInput>(key: K, value: GlossaryInput[K]) {
    setForm(old => ({ ...old, [key]: value }))
  }
  async function save() {
    setPending(true)
    setFailure('')
    try {
      if (editing) await translations.editTerm(editing, form)
      else await translations.addTerm(projectId, form)
      setEditing(undefined)
      setOpen(false)
      setForm(empty)
      onChange()
      refresh()
    } catch (err) { setFailure(messageOf(err)) }
    finally { setPending(false) }
  }
  async function remove(term: GlossaryTerm) {
    setPending(true)
    setFailure('')
    try {
      await translations.removeTerm(term)
      setRemoving(undefined)
      onChange()
      refresh()
    } catch (err) { setFailure(messageOf(err)) }
    finally { setPending(false) }
  }
  return <section className="card translate-card">
    <div className="section-heading"><h2>Project glossary</h2><button className="button outline compact" onClick={() => {
      setForm(empty); setEditing(undefined); setFailure(''); setOpen(true)
    }}><Plus size={16} /> Add term</button></div>
    <p className="muted">Lock terms to apply the same Tamil wording in future runs. Changing the glossary makes previous runs stale.</p>
    {(error || failure && !removing) && <Notice>{error || failure}</Notice>}
    {loading && !data && <Loading>Loading glossary…</Loading>}
    {!loading && !data?.length && <p>No curated terms yet.</p>}
    {data?.length ? <ul className="translation-list">
      {data.map(term => <li key={term.id}>
        <div className="truncate"><strong>{term.english}</strong><p lang="ta">{term.tamil}</p>{term.locked && <small>Locked</small>}</div>
        <div className="button-row">
          <button className="icon-button" aria-label={`Edit ${term.english}`} onClick={() => {
            setEditing(term)
            setForm({ english: term.english, tamil: term.tamil, pronunciation: term.pronunciation, notes: term.notes, locked: term.locked })
            setOpen(true)
          }}><Pencil size={16} /></button>
          <button className="icon-button delete-icon" aria-label={`Delete ${term.english}`} onClick={() => {
            setFailure(''); setRemoving(term)
          }}><Trash2 size={16} /></button>
        </div>
      </li>)}
    </ul> : null}
    {open && <form className="translation-form" onSubmit={event => { event.preventDefault(); void save() }}>
      <label className="field">English term<input required value={form.english} maxLength={160} onChange={event => update('english', event.target.value)} /></label>
      <label className="field">Tamil term<input lang="ta" required value={form.tamil} maxLength={160} onChange={event => update('tamil', event.target.value)} /></label>
      <label className="field">Pronunciation hint<input value={form.pronunciation} maxLength={160} onChange={event => update('pronunciation', event.target.value)} /></label>
      <label className="field">Context note<input value={form.notes} maxLength={500} onChange={event => update('notes', event.target.value)} /></label>
      <label className="check-label"><input type="checkbox" checked={form.locked} onChange={event => update('locked', event.target.checked)} /> Lock this wording</label>
      <div className="button-row"><button className="button primary" disabled={pending}>Save term</button>
        <button className="button outline" type="button" disabled={pending} onClick={() => setOpen(false)}>Cancel</button></div>
    </form>}
    {removing && <Confirm heading="Delete glossary term?" action="Delete term" busy={pending}
      onCancel={() => setRemoving(undefined)} onConfirm={() => remove(removing)}>
      <p>Future translation runs will omit this curated entry for {removing.english}.</p>
      {failure && <Notice>{failure}</Notice>}
    </Confirm>}
  </section>
}
