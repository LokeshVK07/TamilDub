import { Check, ChevronLeft, Clipboard, Download, Flag, Play, Search } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useBeforeUnload, useBlocker, useParams } from 'react-router-dom'
import { api, ApiError, messageOf, url } from './api'
import type { Segment, Transcript } from './api'
import { useResource } from './hooks'
import { PageHeader } from './Projects'
import { Confirm, Loading, Notice, Status, time } from './ui'
import { VideoPlayer } from './VideoPlayer'
import type { PlayerHandle } from './VideoPlayer'

const downloads: Record<string, string> = {
  TRANSCRIPT_TEXT: 'TXT', CURRENT_TRANSCRIPT: 'JSON', ENGLISH_SRT: 'SRT', ENGLISH_VTT: 'VTT',
  REVIEWED_TRANSCRIPT: 'Approved JSON', RAW_TRANSCRIPT: 'Raw ASR', TRANSCRIPTION_REPORT: 'Quality report', SOURCE_VIDEO: 'Source video',
}

export function SegmentCard({ segment, draft, busy, conflict, onChange, onSave, onReview, onPlay, onReload, onSpeaker }: {
  segment: Segment; draft?: string; busy: boolean; conflict: boolean;
  onChange: (text: string) => void; onSave: () => void; onReview: () => void;
  onPlay: () => void; onReload: () => void;
  onSpeaker?: (speaker: string | null) => void;
}) {
  const changed = draft !== undefined
  const reviewed = segment.review_status !== 'pending'
  const [speakerDraft, setSpeakerDraft] = useState<{ revision: number; input: string }>()
  const speaker = speakerDraft?.revision === segment.revision ? speakerDraft.input : segment.speaker_id ?? ''
  return <article className="segment">
    <div className="segment-time">
      <button className="button play-button" onClick={onPlay} aria-label={`Play segment ${segment.segment_index + 1}`}><Play size={16} /></button>
      <div><strong>{time(segment.start_ms, true)}</strong><small>{time(segment.end_ms, true)}</small></div>
    </div>
    <div className="segment-body">
      <div className="segment-top"><h3>Segment {segment.segment_index + 1}</h3>
        <span className={`segment-status ${reviewed ? 'reviewed' : ''}`}>{changed ? 'Unsaved' : reviewed ? (segment.review_status === 'approved' ? 'Approved' : 'Reviewed') : 'Pending review'}</span>
      </div>
      <textarea aria-label={`Segment ${segment.segment_index + 1} English dialogue`} value={draft ?? segment.source_text}
        maxLength={4000} rows={2} onChange={event => onChange(event.target.value)} disabled={busy} />
      {segment.source_text !== segment.original_text.trim() && <details className="original"><summary>Original recognition</summary><p>{segment.original_text}</p></details>}
      {onSpeaker && <details className="original"><summary>{segment.speaker_id ? `Speaker ${segment.speaker_id}` : 'Assign speaker'}</summary>
        <div className="button-row">
          <label className="field">Speaker label<input value={speaker} maxLength={48} disabled={busy || changed || conflict}
            onChange={event => setSpeakerDraft({ revision: segment.revision, input: event.target.value })} /></label>
          <button className="button outline compact" type="button" disabled={busy || changed || conflict || speaker.trim() === (segment.speaker_id ?? '')}
            onClick={() => onSpeaker(speaker.trim() || null)}>Save speaker</button>
        </div>
      </details>}
      {segment.quality_flags.length > 0 && <ul className="flag-list" aria-label="Quality warnings">
        {segment.quality_flags.map(flag => <li key={flag}><Flag size={13} />{flag.toLowerCase().replaceAll('_', ' ')}</li>)}
      </ul>}
      {conflict && <Notice>Your draft is retained. Reload this segment’s saved revision before applying it again. <button className="text-button" onClick={onReload}>Reload revision</button></Notice>}
      <div className="button-row">
        {changed && <button className="button primary compact" disabled={busy || conflict || !draft.trim()} onClick={onSave}>Save changes</button>}
        <button className="button outline compact" disabled={busy || changed || conflict} onClick={onReview}>
          <Check size={16} /> {reviewed ? 'Mark pending' : 'Mark reviewed'}
        </button>
      </div>
    </div>
  </article>
}

interface Draft { text: string; revision: number }

export function TranscriptPage() {
  const { projectId = '' } = useParams()
  const loadTranscript = useCallback((signal: AbortSignal) => api.transcript(projectId, signal), [projectId])
  const loadArtifacts = useCallback((signal: AbortSignal) => api.artifacts(projectId, signal), [projectId])
  const loadProject = useCallback((signal: AbortSignal) => api.project(projectId, signal), [projectId])
  const { data, setData, error, loading, refresh } = useResource(loadTranscript)
  const { data: project } = useResource(loadProject)
  const { data: artifacts, error: artifactError, loading: artifactsLoading, refresh: refreshArtifacts } = useResource(loadArtifacts)
  const [drafts, setDrafts] = useState<Record<string, Draft>>({})
  const [conflicts, setConflicts] = useState<string[]>([])
  const [search, setSearch] = useState('')
  const [flaggedOnly, setFlaggedOnly] = useState(false)
  const [problem, setProblem] = useState('')
  const [feedback, setFeedback] = useState('')
  const [saving, setSaving] = useState('')
  const player = useRef<PlayerHandle>(null)
  const unsaved = Object.keys(drafts).length > 0
  const blocker = useBlocker(unsaved)
  useBeforeUnload(useCallback(event => {
    if (unsaved) { event.preventDefault(); event.returnValue = '' }
  }, [unsaved]))
  useEffect(() => {
    if (!feedback) return
    const timer = setTimeout(() => setFeedback(''), 4500)
    return () => clearTimeout(timer)
  }, [feedback])

  function updateDraft(segment: Segment, text: string) {
    setDrafts(previous => {
      const next = { ...previous }
      if (text === segment.source_text && !conflicts.includes(segment.id)) delete next[segment.id]
      else next[segment.id] = { text, revision: previous[segment.id]?.revision ?? segment.revision }
      return next
    })
  }

  async function reloadRevision(segment: Segment) {
    try {
      const fresh = await api.transcript(projectId)
      const latest = fresh.segments.find(row => row.id === segment.id)
      if (!latest) throw new Error('The segment is no longer available.')
      setData(fresh)
      setDrafts(previous => {
        const draft = previous[segment.id]
        const next = { ...previous }
        if (!draft || draft.text === latest.source_text) delete next[segment.id]
        else next[segment.id] = { text: draft.text, revision: latest.revision }
        return next
      })
      setConflicts(previous => previous.filter(id => id !== segment.id))
      setProblem('')
      refreshArtifacts()
    } catch (reason) { setProblem(messageOf(reason)) }
  }

  async function mutate(key: string, work: () => Promise<void>) {
    setProblem('')
    setSaving(key)
    try {
      await work()
      setData(await api.transcript(projectId))
      refreshArtifacts()
    } catch (reason) {
      setProblem(messageOf(reason))
      if (reason instanceof ApiError && reason.code === 'REVISION_CONFLICT') {
        if (key !== 'approve') setConflicts(previous => [...new Set([...previous, key])])
        else { refresh(); refreshArtifacts() }
      }
    } finally { setSaving('') }
  }

  function save(segment: Segment) {
    const draft = drafts[segment.id]
    if (!draft) return
    void mutate(segment.id, async () => {
      const saved = await api.edit(segment.id, draft.revision, { source_text: draft.text })
      setData(previous => previous && ({ ...previous, segments: previous.segments.map(row => row.id === saved.id ? saved : row) }))
      setDrafts(previous => {
        const next = { ...previous }
        delete next[segment.id]
        return next
      })
      setFeedback('Changes saved.')
    })
  }

  function review(segment: Segment) {
    void mutate(segment.id, async () => {
      await api.edit(segment.id, segment.revision, { reviewed: segment.review_status === 'pending' })
      setFeedback('Review status saved.')
    })
  }

  async function copy(transcript: Transcript) {
    try {
      await navigator.clipboard.writeText(transcript.segments.map(row => row.source_text).join('\n'))
      setFeedback('Saved transcript copied.')
    } catch (reason) { setProblem(messageOf(reason)) }
  }

  async function play(segment: Segment) {
    try { await player.current?.playInterval(segment.start_ms, segment.end_ms) }
    catch { setProblem('This segment could not be played. Check the video preview and try again.') }
  }

  const pending = data?.segments.filter(row => row.quality_flags.length && row.review_status === 'pending').length ?? 0
  const approved = Boolean(data && data.approved_transcript_version === data.transcript_version)
  const listed = data?.segments.filter(row => (!flaggedOnly || row.quality_flags.length > 0) &&
    (drafts[row.id]?.text ?? row.source_text).toLowerCase().includes(search.trim().toLowerCase())) ?? []
  const back = `/projects/${projectId}`
  return <div className="stack">
    <Link className="back-link" to={back}><ChevronLeft size={17} /> Project details</Link>
    <PageHeader title="English transcript" description={project?.name} actions={data && <Status status={data.status} />} />
    {(error || artifactError || problem) && <Notice>{problem || error || artifactError}
      {error && <button className="text-button" onClick={refresh}>Reload transcript</button>}
      {artifactError && <button className="text-button" onClick={refreshArtifacts}>Reload downloads</button>}
    </Notice>}
    {feedback && <Notice tone="success">{feedback}</Notice>}
    {loading && !data && <Loading>Loading transcript…</Loading>}
    {data && (data.segments.length > 0 ? <div className="editor-grid">
      <div className="editor-side">
        <VideoPlayer ref={player} projectId={projectId} version={data.transcript_version} previewWarning={project?.preview_warning} />
        <section className="card editor-summary">
          <h2>Review and approve</h2>
          <p>{approved ? 'This version is approved for localisation.' : pending ?
            `Review ${pending} flagged ${pending === 1 ? 'segment' : 'segments'} before approval.` :
            'Inspect the dialogue and approve this version when it is ready.'}</p>
          <button className="button primary" disabled={approved || Boolean(pending) || unsaved || Boolean(saving)}
            onClick={() => mutate('approve', async () => {
              await api.approve(projectId, data.transcript_version)
              setFeedback('Transcript approved.')
            })}><Check size={17} /> {approved ? 'Approved' : 'Approve transcript'}</button>
          {unsaved && <p className="muted">Save your changes before approving.</p>}
        </section>
        <section className="card editor-summary">
          <h2><Download size={18} /> Downloads</h2>
          <div className="button-row">
            {(artifactsLoading ? [] : artifacts ?? []).filter(item => downloads[item.type]).map(item =>
              <a className="button outline compact" key={item.id} href={url(`/artifacts/${item.id}/download`)}>{downloads[item.type]}</a>)}
            {artifactsLoading && <Loading>Loading downloads…</Loading>}
          </div>
        </section>
      </div>
      <section className="card dialogue" aria-label="Dialogue segments">
        <div className="dialogue-toolbar">
          <div className="section-heading"><div><h2>Dialogue</h2>
            <p className="muted">{data.segments.length} segments · {data.segments.filter(row => row.quality_flags.length).length} flagged · {data.segments.filter(row => row.review_status !== 'pending').length} reviewed</p></div>
            <button className="icon-button" aria-label="Copy saved transcript" onClick={() => copy(data)}><Clipboard size={19} /></button>
          </div>
          <div className="dialogue-filters">
            <label className="search"><Search size={17} /><input type="search" aria-label="Search dialogue" placeholder="Search dialogue" value={search}
              onChange={event => setSearch(event.target.value)} /></label>
            <label className="check-label"><input type="checkbox" checked={flaggedOnly} onChange={event => setFlaggedOnly(event.target.checked)} /> Flagged only</label>
          </div>
        </div>
        {listed.length ? listed.map(segment => <SegmentCard key={segment.id} segment={segment} draft={drafts[segment.id]?.text}
          busy={Boolean(saving)} conflict={conflicts.includes(segment.id)} onChange={text => updateDraft(segment, text)}
          onSave={() => save(segment)} onReview={() => review(segment)} onPlay={() => play(segment)} onReload={() => reloadRevision(segment)}
          onSpeaker={speaker => void mutate(segment.id, async () => { await api.edit(segment.id, segment.revision, { speaker_id: speaker }) })} />)
          : <div className="empty"><p>No dialogue matches these filters.</p></div>}
      </section>
    </div> : <Notice tone="info">There is no editable dialogue for this project yet. <Link to={back}>View project status</Link>.</Notice>)}
    {blocker.state === 'blocked' && <Confirm heading="Discard unsaved edits?" action="Discard and leave"
      onCancel={() => blocker.reset()} onConfirm={() => blocker.proceed()}><p>Your unsaved dialogue changes will be lost.</p></Confirm>}
  </div>
}
