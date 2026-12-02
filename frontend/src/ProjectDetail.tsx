import { AudioLines, ChevronLeft, CircleCheck, Film, FileText, RefreshCw, Trash2 } from 'lucide-react'
import { useCallback, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, messageOf, url } from './api'
import type { Job, ProjectDetail as ProjectData } from './api'
import { isActive, useProject, useResource } from './hooks'
import { PageHeader, UploadForm } from './Projects'
import { Confirm, formatDate, Loading, Notice, RuntimeNote, runtimeLoader, size, Status, time } from './ui'
import { VideoPlayer } from './VideoPlayer'

const phases = [
  { name: 'Validate source', stages: ['validating'] },
  { name: 'Prepare media', stages: ['extracting', 'preview'] },
  { name: 'Load model', stages: ['preparing_model'] },
  { name: 'Recognise dialogue', stages: ['transcribing'] },
  { name: 'Validate and export', stages: ['validating_transcript', 'exporting'] },
]

export function JobProgress({ job }: { job: Job }) {
  const current = job.status === 'completed' ? phases.length : phases.findIndex(phase => phase.stages.includes(job.stage))
  const active = job.status === 'running' || job.status === 'queued'
  const indeterminate = job.status === 'running' && ['preparing_model', 'extracting', 'preview'].includes(job.stage)
  return <section className="card processing" aria-label="Transcription progress">
    <div className="section-heading"><div><h2>Transcription progress</h2><p role="status">{job.message}</p></div>
      {active && !indeterminate && <strong>{job.progress}%</strong>}
    </div>
    {active && <progress max="100" value={indeterminate ? undefined : job.progress} aria-label="Processing progress" />}
    {(current >= 0 || active) && <ol className="pipeline">
      {phases.map((phase, index) => <li key={phase.name} className={index <= current ? 'reached' : ''}
          aria-current={index === current ? 'step' : undefined}>
        {index < current ? <CircleCheck size={17} /> : <span className="pipeline-dot" />}
        <span>{phase.name}</span>
      </li>)}
    </ol>}
    {job.attempt_count > 0 && <small className="muted">Attempt {job.attempt_count} of {job.max_retries + 1}</small>}
  </section>
}

function Metadata({ project }: { project: ProjectData }) {
  const metadata = project.media_metadata
  return <section className="card metadata">
    <div className="section-heading"><h2><Film size={19} /> Source media</h2></div>
    <dl><dt>File</dt><dd>{project.original_filename || 'Pending upload'}</dd><dt>Updated</dt><dd>{formatDate(project.updated_at)}</dd>
      {project.duration_ms !== null && <><dt>Duration</dt><dd>{time(project.duration_ms, true)}</dd></>}
      {project.file_size_bytes !== null && <><dt>Size</dt><dd>{size(project.file_size_bytes)}</dd></>}
      {project.width && <><dt>Resolution</dt><dd>{project.width} × {project.height}</dd></>}
      {project.video_codec && <><dt>Video</dt><dd>{project.container_format?.toUpperCase()} · {project.video_codec.toUpperCase()}
        {metadata?.frame_rate ? ` · ${Number(metadata.frame_rate.toFixed(2))} fps` : ''}</dd></>}
      {project.audio_codec && <><dt>Audio</dt><dd>{project.audio_codec.toUpperCase()} · stream {project.selected_audio_stream}</dd></>}
      {metadata && <><dt>Audio offset</dt><dd>{metadata.audio_offset_ms} ms{metadata.offset_verified ? '' : ' (estimated)'}</dd></>}
    </dl>
  </section>
}

export function ProjectDetails() {
  const { projectId = '' } = useParams()
  const navigate = useNavigate()
  const { data, error, loading, refresh, pollError } = useProject(projectId)
  const { data: runtime } = useResource(runtimeLoader)
  const noSpeech = data?.status === 'no_speech'
  const loadNoSpeechArtifacts = useCallback(
    (signal: AbortSignal) => noSpeech ? api.artifacts(projectId, signal) : Promise.resolve([]),
    [noSpeech, projectId],
  )
  const { data: noSpeechArtifacts } = useResource(loadNoSpeechArtifacts)
  const [operation, setOperation] = useState('')
  const [actionError, setActionError] = useState('')
  const [confirm, setConfirm] = useState(false)
  async function action(label: string, work: () => Promise<unknown>) {
    setOperation(label)
    setActionError('')
    try {
      await work()
      if (label !== 'delete') refresh()
    } catch (reason) {
      setActionError(messageOf(reason))
    } finally {
      setOperation('')
    }
  }
  if (!data) return <div className="stack">
    <Link className="back-link" to="/projects"><ChevronLeft size={17} /> Projects</Link>
    {error ? <Notice>{error} <button className="text-button" onClick={refresh}>Retry</button></Notice> : loading && <Loading>Loading project…</Loading>}
  </div>
  const job = data.latest_job
  const hasTranscript = ['needs_review', 'transcript_ready', 'transcript_approved'].includes(data.status)
  const active = isActive(data)
  return <div className="stack">
    <Link className="back-link" to="/projects"><ChevronLeft size={17} /> Projects</Link>
    <PageHeader title={data.name} description="English → Tamil" actions={<div className="button-row">
      <Status status={data.status} />
      <button className="icon-button delete-icon" disabled={Boolean(active) || Boolean(operation)} aria-label="Delete project"
        onClick={() => { setActionError(''); setConfirm(true) }}><Trash2 size={19} /></button>
    </div>} />
    {actionError && !confirm && <Notice>{actionError}</Notice>}
    {(pollError || error) && <Notice>{pollError || error} <button className="text-button" onClick={refresh}>Refresh</button></Notice>}
    {data.status === 'created' && <UploadForm key={data.id} project={data} onUploaded={refresh} />}
    {data.status === 'uploading' && <Loading>Validating source video…</Loading>}
    {data.original_filename && <div className="detail-grid">
      <VideoPlayer key={hasTranscript ? 'transcript' : 'source'} projectId={data.id} version={hasTranscript ? data.transcript_version : 0} previewWarning={data.preview_warning} />
      <Metadata project={data} />
    </div>}
    {job && <JobProgress job={job} />}
    {data.status === 'queued' && <RuntimeNote runtime={runtime} />}
    {noSpeech && <div className="button-row">
      {noSpeechArtifacts?.filter(item => ['SOURCE_VIDEO', 'TRANSCRIPTION_REPORT'].includes(item.type)).map(item =>
        <a key={item.id} className="button outline" href={url(`/artifacts/${item.id}/download`)}>
          {item.type === 'SOURCE_VIDEO' ? 'Download original video' : 'Download quality report'}
        </a>)}
    </div>}
    <div className="button-row">
      {hasTranscript && <Link to={`/projects/${data.id}/transcript`} className="button primary"><FileText size={18} /> Open transcript</Link>}
      {hasTranscript && <Link to={`/projects/${data.id}/translation`} className="button outline">Tamil localisation</Link>}
      {hasTranscript && <Link to={`/projects/${data.id}/dubbing`} className="button outline">Tamil dubbing</Link>}
      {data.original_filename && <Link to={`/projects/${data.id}/workflow`} className="button outline">Automatic dubbing</Link>}
      {['uploaded', 'no_speech'].includes(data.status) && <button className="button primary" disabled={Boolean(operation)}
        onClick={() => action('start', () => api.transcribe(data.id))}><AudioLines size={18} /> {data.status === 'no_speech' ? 'Transcribe again' : 'Start transcription'}</button>}
      {job && ['queued', 'running'].includes(job.status) && <button className="button outline" disabled={job.cancel_requested || Boolean(operation)}
        onClick={() => action('cancel', () => api.cancel(job.job_id))}>{job.cancel_requested ? 'Cancelling…' : 'Cancel transcription'}</button>}
      {job?.can_retry && <button className="button primary" disabled={Boolean(operation)}
        onClick={() => action('retry', () => api.retry(job.job_id))}><RefreshCw size={17} /> Retry transcription</button>}
      {data.status === 'no_speech' && <Link className="button outline" to="/settings">View model settings</Link>}
    </div>
    {confirm && <Confirm heading="Delete project?" action={operation === 'delete' ? 'Deleting…' : 'Delete project'} busy={operation === 'delete'}
      onCancel={() => setConfirm(false)} onConfirm={() => action('delete', async () => {
        await api.delete(data.id)
        navigate('/projects', { replace: true })
      })}>
      <p>This permanently removes <strong>{data.name}</strong> and its local media and transcripts.</p>
      {actionError && <Notice>{actionError}</Notice>}
    </Confirm>}
  </div>
}
