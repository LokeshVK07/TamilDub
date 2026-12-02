import { Check, ChevronLeft, ClipboardCheck, Download, Play, Search } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useBeforeUnload, useBlocker, useNavigate, useParams } from 'react-router-dom'
import { api, messageOf, url } from '../api'
import { useResource } from '../hooks'
import { PageHeader } from '../Projects'
import { Confirm, Loading, Notice, time } from '../ui'
import { VideoPlayer } from '../VideoPlayer'
import type { PlayerHandle } from '../VideoPlayer'
import { qualities, styles, translations } from './api'
import type { Consent, Cue, Estimate, Export, Operation, OperationType, Run } from './api'
import { CostConfirmation } from './CostConfirmation'

interface Draft { text: string; revision: number }

const exportNames: Record<string, string> = {
  TAMIL_JSON: 'Tamil JSON', TAMIL_TXT: 'Tamil TXT', BILINGUAL_JSON: 'Bilingual JSON',
  BILINGUAL_TXT: 'Bilingual TXT', TAMIL_SRT: 'Tamil SRT', TAMIL_VTT: 'Tamil VTT',
  BILINGUAL_SRT: 'Bilingual SRT', QUALITY_REPORT: 'Quality report', TIMING_REPORT: 'Timing report',
  USAGE_SUMMARY: 'Usage summary', APPROVED_TAMIL_JSON: 'Approved Tamil JSON', DUBBING_SCRIPT: 'Dubbing script',
}

const labels: Record<string, string> = {
  validating: 'Checking the frozen source', translation_context: 'Analysing English context',
  translation_translate: 'Translating into Tamil', translation_localize: 'Refining spoken Tamil',
  translation_verify: 'Checking meaning independently', translation_correct: 'Correcting flagged cues',
  translation_backtranslate: 'Checking an English back-translation',
  translation_consistency: 'Checking terminology and voice across cues', translation_exporting: 'Writing translation exports',
  translation_batch_saved: 'Saved a bilingual batch', translation_consistency_checked: 'Checked a consistency batch',
}

const isRunning = (run?: Run) => run?.job?.status === 'queued' || run?.job?.status === 'running'

function BilingualCue({ cue, draft, checked, disabled, saving, update, save, review, select, play }: {
  cue: Cue; draft?: Draft; checked: boolean; disabled: boolean; saving: boolean; update: (value: string) => void;
  save: () => void; review: (reviewed: boolean, note: string) => void; select: () => void; play: () => void;
}) {
  const [note, setNote] = useState('')
  const needsNote = cue.issues.some(issue => issue.severity === 'major' && !issue.resolved)
  const hasCritical = cue.issues.some(issue => issue.severity === 'critical' && !issue.resolved)
  return <article className="bilingual-cue">
    <div className="section-heading">
      <div className="button-row"><button className="icon-button" aria-label={`Play cue ${cue.position + 1}`} onClick={play}><Play size={17} /></button>
        <strong>{time(cue.source.start_ms, true)}–{time(cue.source.end_ms, true)}</strong></div>
      <label className="check-label"><input type="checkbox" checked={checked} onChange={select} disabled={disabled}
        aria-label={`Select cue ${cue.position + 1}`} /> Select cue</label>
    </div>
    <div className="translation-form-grid">
      <div><h3>Approved English</h3><p>{cue.source.source_text}</p></div>
      <label className="field" htmlFor={`tamil-${cue.id}`}>Tamil cue {cue.position + 1}
        <textarea id={`tamil-${cue.id}`} lang="ta" rows={3} maxLength={4000} value={draft?.text ?? cue.draft.tamil_text}
          disabled={disabled || saving} onChange={event => update(event.target.value)} />
      </label>
    </div>
    <div className="button-row">
      <span className="muted">{draft ? 'Unsaved edit' : cue.human_reviewed ? 'Human reviewed' :
        cue.automatically_verified ? 'Semantic review completed' : 'Revalidation required'}</span>
      {cue.timing.status === 'possible_overrun' && <span className="risk-tag">Possible speech overrun</span>}
    </div>
    {cue.issues.length > 0 && <ul className="cue-issues">
      {cue.issues.map((issue, index) => <li key={`${issue.code}-${index}`} data-severity={issue.severity}>
        <strong>{issue.resolved ? 'Reviewed' : issue.severity} · {issue.code.toLowerCase().replaceAll('_', ' ')}</strong>
        <p>{issue.explanation}</p>{issue.resolution_note && <small>{issue.resolution_note}</small>}
      </li>)}
    </ul>}
    <details className="original">
      <summary>Subtitle, speech and pronunciation</summary>
      <div className="bilingual-details">
        <p>Subtitle <span lang="ta">{cue.draft.subtitle_text}</span></p>
        <p>Speech <span lang="ta">{cue.draft.speech_text}</span></p>
        {cue.timing.estimated_duration_ms !== null && <p>Estimated speech duration {time(cue.timing.estimated_duration_ms, true)}</p>}
        {cue.draft.pronunciation_hints.map(hint =>
          <p key={hint.term}>{hint.term} · <span lang="ta">{hint.spoken_as}</span> {hint.note}</p>)}
      </div>
    </details>
    {needsNote && !disabled && !hasCritical && <label className="field">Review resolution note
      <input value={note} maxLength={500} onChange={event => setNote(event.target.value)} />
    </label>}
    <div className="button-row">
      {draft && <button className="button primary compact" disabled={disabled || saving || !draft.text.trim()} onClick={save}>Save Tamil edit</button>}
      <button className="button outline compact" disabled={disabled || saving || Boolean(draft) || !cue.automatically_verified || hasCritical || needsNote && !note.trim()}
        onClick={() => review(!cue.human_reviewed, note)}><Check size={16} /> {cue.human_reviewed ? 'Mark pending' : 'Mark cue reviewed'}</button>
    </div>
  </article>
}

function DownloadList({ entries }: { entries: Export[] }) {
  return <div className="button-row">
    {entries.map(item => <a key={item.id} href={url(`/artifacts/${item.id}/download`)} className="button outline compact">
      <Download size={15} /> {exportNames[item.kind] ?? item.filename}</a>)}
  </div>
}

export function TranslationStudio() {
  const { runId = '' } = useParams()
  const navigate = useNavigate()
  const loadRun = useCallback((signal: AbortSignal) => translations.run(runId, signal), [runId])
  const run = useResource(loadRun)
  const active = isRunning(run.data)
  const revision = run.data?.revision
  const loadSegments = useCallback(async (signal: AbortSignal) => {
    const [segments, quality, usage] = await Promise.all([
      translations.segments(runId, signal), translations.quality(runId, signal), translations.usage(runId, signal),
    ])
    return { segments, quality, usage }
  }, [runId])
  const records = useResource(loadSegments)
  const [historic, setHistoric] = useState<number | null>(null)
  const loadArtifacts = useCallback((signal: AbortSignal) => translations.artifacts(runId, historic, signal), [runId, historic])
  const artifacts = useResource(loadArtifacts)
  const loadRevisions = useCallback((signal: AbortSignal) => translations.revisions(runId, signal), [runId])
  const revisions = useResource(loadRevisions)
  const [drafts, setDrafts] = useState<Record<string, Draft>>({})
  const [selection, setSelection] = useState<string[]>([])
  const [search, setSearch] = useState('')
  const [flaggedOnly, setFlaggedOnly] = useState(false)
  const [saving, setSaving] = useState('')
  const [problem, setProblem] = useState('')
  const [notice, setNotice] = useState('')
  const [directive, setDirective] = useState('')
  const [operation, setOperation] = useState<{ kind: OperationType; body: Operation; estimate: Estimate }>()
  const player = useRef<PlayerHandle>(null)
  const refreshRecords = records.refresh
  const refreshArtifacts = artifacts.refresh
  const refreshRevisions = revisions.refresh
  useEffect(() => {
    if (revision === undefined) return
    refreshRecords()
    refreshArtifacts()
    refreshRevisions()
  }, [revision, active, refreshRecords, refreshArtifacts, refreshRevisions])

  const hasDrafts = Object.keys(drafts).length > 0
  const blocker = useBlocker(hasDrafts)
  useBeforeUnload(useCallback(event => {
    if (hasDrafts) { event.preventDefault(); event.returnValue = '' }
  }, [hasDrafts]))

  const setRun = run.setData
  useEffect(() => {
    if (!active) return
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function poll() {
      let continuePolling = true
      try {
        const next = await translations.run(runId, controller.signal)
        if (!controller.signal.aborted) {
          setRun(next)
          continuePolling = isRunning(next)
        }
      } catch (error) {
        if (!controller.signal.aborted) setProblem(messageOf(error))
      } finally {
        if (!controller.signal.aborted && continuePolling) timer = setTimeout(poll, 2000)
      }
    }
    timer = setTimeout(poll, 2000)
    return () => { controller.abort(); clearTimeout(timer) }
  }, [active, runId, setRun])

  async function mutate(name: string, work: () => Promise<void>) {
    setSaving(name)
    setProblem('')
    setNotice('')
    try { await work() }
    catch (err) { setProblem(messageOf(err)) }
    finally { setSaving('') }
  }

  function update(cue: Cue, value: string) {
    setDrafts(previous => {
      const next = { ...previous }
      if (value === cue.draft.tamil_text) delete next[cue.id]
      else next[cue.id] = { text: value, revision: previous[cue.id]?.revision ?? cue.revision }
      return next
    })
  }

  async function actOnCue(cue: Cue, review?: { reviewed: boolean; resolution_note: string }) {
    await mutate(cue.id, async () => {
      const draft = drafts[cue.id]
      if (review) await translations.edit(cue.id, cue.revision, review)
      else if (draft) {
        const saved = await translations.edit(cue.id, draft.revision, { current_tamil_text: draft.text })
        records.setData(old => old && ({ ...old, segments: { ...old.segments, segments: old.segments.segments.map(item => item.id === cue.id ? saved : item) } }))
        setDrafts(previous => { const next = { ...previous }; delete next[cue.id]; return next })
      }
      run.refresh()
      setOperation(undefined)
      setNotice(review ? 'Cue review saved.' : 'Tamil edit saved. Revalidate it before approval.')
    })
  }

  function quoteOperation(kind: OperationType) {
    if (!run.data) return
    const useCurrentGlossary = kind === 'regenerate' && run.data.dependency_status === 'glossary_changed'
    const body: Operation = { expected_revision: run.data.revision, segment_ids: useCurrentGlossary ? [] : selection,
      instructions: kind === 'regenerate' ? directive : '', use_current_glossary: useCurrentGlossary }
    void mutate('estimate', async () => {
      const estimate = await translations.quoteOperation(runId, kind, body)
      setOperation({ kind, body, estimate })
    })
  }

  function executeOperation(consent: Consent) {
    if (!operation) return
    void mutate('operation', async () => {
      const result = await translations.operation(runId, operation.kind, operation.body, consent)
      if (result.id === runId) setRun(result)
      else navigate(`/translations/${result.id}`)
      setOperation(undefined)
    })
  }

  const current = run.data
  const error = run.error || records.error || artifacts.error || revisions.error || problem
  if (!current) return <>{error ? <Notice>{error}</Notice> : <Loading>Loading translation…</Loading>}</>
  const cues = records.data?.segments.segments ?? []
  const readyToEdit = !active && current.dependency_status === 'current' && current.revision > 0
  const needsReview = cues.some(cue => !cue.automatically_verified ||
    cue.issues.some(issue => !issue.resolved && (issue.severity !== 'minor' || current.profile.quality_mode === 'maximum')) ||
    (cue.timing.status === 'possible_overrun' && !cue.human_reviewed))
  const canApprove = readyToEdit && current.status === 'draft' && cues.length === current.source_segment_count && !needsReview
  const filtered = cues.filter(cue =>
    (!flaggedOnly || cue.timing.status === 'possible_overrun' || cue.issues.some(issue => !issue.resolved) || !cue.automatically_verified) &&
    [cue.source.source_text, drafts[cue.id]?.text ?? cue.draft.tamil_text].some(value => value.toLowerCase().includes(search.trim().toLowerCase())))
  return <div className="stack translation-workspace">
    <Link className="back-link" to={`/projects/${current.project_id}/translation`}><ChevronLeft size={17} /> Tamil localisation</Link>
    <PageHeader title={`Translation ${current.sequence}`} description={`English source v${current.source_version} · ${styles[current.profile.localization_style]} · ${qualities[current.profile.quality_mode]} quality`}
      actions={<span className="status status-transcript_ready">{current.status === 'approved' ? 'Approved' : current.status === 'stale' ? 'Stale source or glossary' : 'Draft'}</span>} />
    {error && <Notice>{error}{hasDrafts && <> Your drafts are still in the editor. <button className="text-button" onClick={() => {
      void mutate('reload', async () => {
        const latest = await translations.segments(runId)
        records.setData(old => old && ({ ...old, segments: latest }))
        setDrafts(old => Object.fromEntries(Object.entries(old).map(([id, value]) => [id,
          { ...value, revision: latest.segments.find(cue => cue.id === id)?.revision ?? value.revision }])))
        run.refresh()
      })
    }}>Load latest saved revisions</button></>}</Notice>}
    {notice && <Notice tone="success">{notice}</Notice>}
    {current.status === 'stale' && <Notice tone="info">The approved English source or glossary changed. Start a new run to publish a current dubbing script.</Notice>}
    {current.dependency_status === 'glossary_changed' && current.revision > 0 && !active &&
      <section className="card translate-card">
        <h2>Apply the current glossary</h2>
        <p>Start a separate run and regenerate cues affected by the changed terms. Other cues carry forward.</p>
        <button className="button outline" disabled={Boolean(saving) || hasDrafts} onClick={() => quoteOperation('regenerate')}>Estimate glossary refresh</button>
      </section>}
    {current.job && (active || current.job.status !== 'completed') && <section className="card translate-card">
      <h2>{active ? 'Translation progress' : 'Translation job ended'}</h2>
      <p role="status">{current.job.error?.message || labels[current.job.stage] || current.job.message}</p>
      {active && <><progress max={100} value={current.job.stage.startsWith('translation_') && !current.job.stage.endsWith('_saved') &&
        current.job.status === 'running' ? undefined : current.job.progress} aria-label="Translation progress" />
        <small>{current.job.progress}% completed · {current.cache_hits} saved results reused</small></>}
      <div className="button-row">
        {active && <button className="button outline" disabled={Boolean(saving) || current.job.cancel_requested}
          onClick={() => mutate('cancel', async () => { await api.cancel(current.job!.job_id); run.refresh() })}>Cancel translation</button>}
        {current.job.can_retry && !active && current.status !== 'stale' && <button className="button outline" disabled={Boolean(saving)}
          onClick={() => mutate('retry', async () => { await api.retry(current.job!.job_id); run.refresh() })}>Retry job</button>}
      </div>
    </section>}
    <div className="translation-studio-grid">
      <div className="stack">
        <VideoPlayer ref={player} projectId={current.project_id} version={current.source_version} />
        <section className="card translate-card">
          <h2><ClipboardCheck size={19} /> Approve translation</h2>
          <p className="muted">{current.status === 'approved' ? 'This revision is approved for the dubbing script.' :
            'Resolve critical and major findings, revalidate edits, and review timing warnings before approval.'}</p>
          <div className="button-row"><button className="button primary" disabled={!canApprove || hasDrafts || Boolean(saving)}
            onClick={() => mutate('approve', async () => {
              setRun(await translations.approve(runId, current.revision)); setHistoric(null); setNotice('Tamil translation approved.')
            })}><Check size={17} /> Approve translation</button></div>
        </section>
        {records.data && <section className="card translate-card">
          <h2>Quality and usage</h2>
          <dl className="translation-metrics">
            <div><dt>Translated cues</dt><dd>{records.data.quality.translated_segments} / {current.source_segment_count}</dd></div>
            <div><dt>Critical findings</dt><dd>{records.data.quality.critical_issues}</dd></div>
            <div><dt>Major findings</dt><dd>{records.data.quality.major_issues}</dd></div>
            <div><dt>Timing risks</dt><dd>{records.data.quality.timing_risks}</dd></div>
            <div><dt>Provider requests</dt><dd>{records.data.usage.request_count}</dd></div>
            <div><dt>Estimated total</dt><dd>${records.data.usage.estimated_total_usd} USD</dd></div>
          </dl>
          {Number(records.data.usage.uncertain_usage_usd) > 0 && <Notice tone="info">Includes reserved usage for an uncertain provider outcome.</Notice>}
        </section>}
        <section className="card translate-card">
          <h2><Download size={19} /> Translation exports</h2>
          <label className="field">Export revision
            <select value={historic ?? ''} onChange={event => setHistoric(event.target.value ? Number(event.target.value) : null)}>
              <option value="">Current revision</option>
              {revisions.data?.map(item => <option key={item.revision} value={item.revision}>Revision {item.revision} · {item.approval}</option>)}
            </select>
          </label>
          {artifacts.loading ? <Loading>Loading exports…</Loading> : artifacts.data?.length ? <>
            {artifacts.data.some(item => item.historical) && <p className="muted">Historical export. Tamil captions use the English source timeline.</p>}
            <DownloadList entries={artifacts.data} />
          </> : <p>No exports are available for this revision.</p>}
        </section>
        {current.run_glossary.length > 0 && <section className="card translate-card">
          <h2>Run glossary</h2><ul className="translation-list">
            {current.run_glossary.map(term => <li key={term.english}><span>{term.english}</span><span lang="ta">{term.tamil}</span><small>{term.locked ? 'Locked' : term.origin === 'suggested' ? 'Suggested' : 'Curated'}</small></li>)}
          </ul>
        </section>}
      </div>
      <div className="stack">
        <section className="card translate-card">
          <div className="section-heading"><h2>Bilingual cues</h2><span className="muted">{selection.length} selected</span></div>
          <div className="dialogue-filters"><label className="search"><Search size={17} />
            <input type="search" placeholder="Search English or Tamil" aria-label="Search English or Tamil" value={search} onChange={event => setSearch(event.target.value)} />
          </label><label className="check-label"><input type="checkbox" checked={flaggedOnly} onChange={event => setFlaggedOnly(event.target.checked)} /> Flagged only</label></div>
          {readyToEdit && <details className="original">
            <summary>Regenerate or revalidate cues</summary>
            <div className="translation-form">
              <p className="muted">Select cues to limit the operation. With no selection, the operation covers the whole transcript.</p>
              <label className="field">Regeneration guidance<input value={directive} maxLength={1000} onChange={event => { setDirective(event.target.value); setOperation(undefined) }} /></label>
              <div className="button-row">
                <button className="button outline compact" disabled={hasDrafts || Boolean(saving)} onClick={() => quoteOperation('regenerate')}>Estimate regeneration</button>
                <button className="button outline compact" disabled={hasDrafts || Boolean(saving)} onClick={() => quoteOperation('revalidate')}>Estimate revalidation</button>
              </div>
            </div>
          </details>}
        </section>
        {operation && <CostConfirmation key={operation.estimate.estimate_id} estimate={operation.estimate} busy={Boolean(saving)}
          action={operation.kind === 'regenerate' ? 'Queue regeneration' : 'Queue revalidation'} onConfirm={executeOperation} />}
        <section className="card" aria-label="Bilingual editor">
          {records.loading && !cues.length && <div className="translate-card"><Loading>Loading bilingual cues…</Loading></div>}
          {!records.loading && !filtered.length && <div className="translate-card"><p>{cues.length ? 'No cues match these filters.' : 'Translated cues will appear when the worker saves a batch.'}</p></div>}
          {filtered.map(cue => <BilingualCue key={cue.id} cue={cue} draft={drafts[cue.id]} checked={selection.includes(cue.source.id)}
            disabled={!readyToEdit} saving={Boolean(saving)} update={value => update(cue, value)} save={() => actOnCue(cue)}
            review={(reviewed, note) => actOnCue(cue, { reviewed, resolution_note: note })}
            select={() => {
              setSelection(old => old.includes(cue.source.id) ? old.filter(id => id !== cue.source.id) : [...old, cue.source.id])
              setOperation(undefined)
            }} play={() => player.current?.playInterval(cue.source.start_ms, cue.source.end_ms).catch(err => setProblem(messageOf(err)))} />)}
        </section>
      </div>
    </div>
    {blocker.state === 'blocked' && <Confirm heading="Discard unsaved Tamil edits?" action="Discard and leave"
      onCancel={() => blocker.reset()} onConfirm={() => blocker.proceed()}><p>Your unsaved Tamil dialogue changes will be lost.</p></Confirm>}
  </div>
}
