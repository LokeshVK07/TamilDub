import { AudioLines, ChevronLeft, ChevronRight, Film, FolderOpen, Plus, RefreshCw, Trash2, UploadCloud } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, messageOf, uploadVideo } from './api'
import type { Project, Runtime } from './api'
import { useResource } from './hooks'
import { Confirm, EmptyProjects, formatDate, Loading, Notice, RuntimeNote, runtimeLoader, size, Status, time } from './ui'

const wave = [14, 25, 19, 32, 44, 63, 37, 70, 92, 65, 118, 154, 90, 139, 173, 122, 78, 145, 119, 80, 99, 61, 72, 48, 32, 49, 27, 32, 19, 15, 25, 11]

function HomeBanner() {
  return <section className="hero">
    <div className="hero-content">
      <span className="hero-kicker"><AudioLines size={17} /> English transcription studio</span>
      <h1>Every video.<br />In your language.</h1>
      <p>Turn English video into editable, timestamped dialogue. Review your transcript and export subtitles to prepare for Tamil localisation.</p>
      <div className="button-row"><Link className="button hero-button" to="/projects/new"><Plus size={18} /> Create a project</Link>
        <Link className="button hero-secondary" to="/projects">View projects</Link></div>
    </div>
    <div className="wave-graphic" aria-hidden="true">
      <div className="wave-grid" />
      <div className="wave-bars">{wave.map((height, index) =>
        <i key={index} style={{ height, opacity: 0.3 + (1 - Math.abs(index - 15) / 17) * 0.55 }} />)}</div>
    </div>
  </section>
}

export function ProjectsPage({ home = false }: { home?: boolean }) {
  const [offset, setOffset] = useState(0)
  const load = useCallback((signal: AbortSignal) => api.projects(offset, signal), [offset])
  const { data, error, loading, refresh } = useResource(load)
  const [selected, setSelected] = useState<Project>()
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState('')
  async function remove() {
    if (!selected) return
    setDeleting(true)
    setDeleteError('')
    try {
      await api.delete(selected.id)
      setSelected(undefined)
      if (data?.items.length === 1 && offset > 0) setOffset(offset - 25)
      else refresh()
    } catch (reason) {
      setDeleteError(messageOf(reason))
    } finally {
      setDeleting(false)
    }
  }
  return <div className="stack">
    {home && <HomeBanner />}
    <section aria-label="Projects">
      <div className="section-heading projects-heading">
        <div>{home ? <h2>Recent projects</h2> : <h1>Projects</h1>}
          <p className="muted">{data ? `${data.total} ${data.total === 1 ? 'project' : 'projects'} in your workspace` : 'Your video and transcript projects'}</p>
        </div>
        <button className="button outline compact" disabled={loading} onClick={refresh}><RefreshCw size={16} /> Refresh</button>
      </div>
      {error && <Notice>{error}</Notice>}
      {loading && !data ? <Loading>Loading projects…</Loading> : data && (data.items.length
        ? <div className="project-list">
          {data.items.map(project => <article className="project-row" key={project.id}>
            <Link to={`/projects/${project.id}`} className="project-main">
              <span className="icon-tile"><Film size={22} /></span><div className="truncate">
                <h3>{project.name}</h3><p>{project.original_filename || 'Source video pending'} · English → Tamil</p>
              </div>
            </Link>
            <div className="project-cell"><span className="field-label">Status</span><Status status={project.status} /></div>
            <div className="project-cell secondary-cell"><span className="field-label">Duration</span>{project.duration_ms === null ? '—' : time(project.duration_ms)}</div>
            <div className="project-cell date-cell"><span className="field-label">Updated</span>{formatDate(project.updated_at)}</div>
            <div className="button-row"><Link to={`/projects/${project.id}`} className="icon-button" aria-label={`Open ${project.name}`}><FolderOpen size={19} /></Link>
              <button className="icon-button delete-icon" aria-label={`Delete ${project.name}`} onClick={() => {
                setSelected(project); setDeleteError('')
              }}><Trash2 size={18} /></button>
            </div>
          </article>)}
        </div> : <EmptyProjects />)}
      {data && data.total > 25 && <div className="button-row pagination">
        <button className="button outline compact" disabled={offset === 0 || loading} onClick={() => setOffset(offset - 25)}><ChevronLeft size={16} /> Previous</button>
        <button className="button outline compact" disabled={offset + 25 >= data.total || loading} onClick={() => setOffset(offset + 25)}>Next <ChevronRight size={16} /></button>
      </div>}
    </section>
    {selected && <Confirm heading="Delete project?" action={deleting ? 'Deleting…' : 'Delete project'} busy={deleting}
      onCancel={() => setSelected(undefined)} onConfirm={remove}>
      <p>This permanently removes <strong>{selected.name}</strong> and its local media and transcripts.</p>
      {deleteError && <Notice>{deleteError}</Notice>}
    </Confirm>}
  </div>
}

export function validateFile(file: File, runtime: Runtime) {
  const extension = /\.([^.]+)$/.exec(file.name)?.[1].toLowerCase()
  if (!extension || !runtime.allowed_video_extensions.includes(extension)) return 'Choose a supported video format.'
  if (!file.size) return 'The video file is empty.'
  if (file.size > runtime.max_upload_size_mb * 1024 ** 2) return `The video exceeds the ${runtime.max_upload_size_mb} MiB limit.`
  return ''
}

export function UploadForm({ project, onUploaded }: { project?: Project; onUploaded?: () => void }) {
  const navigate = useNavigate()
  const { data: runtime, error: runtimeError, loading, refresh } = useResource(runtimeLoader)
  const [name, setName] = useState('')
  const [file, setFile] = useState<File>()
  const [dragging, setDragging] = useState(false)
  const [error, setError] = useState('')
  const [stage, setStage] = useState<'idle' | 'creating' | 'uploading' | 'queueing'>('idle')
  const [progress, setProgress] = useState(0)
  const [savedProject, setSavedProject] = useState(project?.id)
  const controller = useRef<AbortController | null>(null)
  const busy = stage !== 'idle'
  useEffect(() => () => controller.current?.abort(), [])
  function choose(selected: File | undefined) {
    if (!selected || !runtime || busy) return
    setFile(selected)
    setError(validateFile(selected, runtime))
  }
  async function submit(event: FormEvent) {
    event.preventDefault()
    const automatic = ((event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null)?.value === 'automatic'
    const destination = (id: string) => automatic ? `/projects/${id}/workflow` : `/projects/${id}`
    if (busy || controller.current || !file || !runtime) return
    const invalid = validateFile(file, runtime)
    if (invalid) { setError(invalid); return }
    if (!savedProject && !name.trim()) { setError('Enter a project name.'); return }
    const abort = new AbortController()
    controller.current = abort
    let id = savedProject
    let uploaded = false
    setError('')
    setProgress(0)
    try {
      if (!id) {
        setStage('creating')
        id = (await api.create(name.trim())).id
        setSavedProject(id)
      } else if (savedProject) {
        const previous = await api.project(savedProject, abort.signal)
        if (previous.status !== 'created') {
          if (onUploaded) onUploaded()
          else navigate(destination(savedProject))
          return
        }
      }
      if (abort.signal.aborted) return
      setStage('uploading')
      await uploadVideo(id, file, setProgress, abort.signal)
      uploaded = true
      setStage('queueing')
      if (!automatic) await api.transcribe(id)
      if (onUploaded) onUploaded()
      else navigate(destination(id))
    } catch (reason) {
      setError(uploaded ? `The video was saved. ${messageOf(reason)} Open the project to start transcription.` : messageOf(reason))
      if (uploaded && onUploaded) onUploaded()
    } finally {
      controller.current = null
      setStage('idle')
    }
  }
  return <div className="upload-layout">
    <form className="card upload-card" onSubmit={submit}>
      {!project && <label className="field">Project name
        <input autoComplete="off" required maxLength={100} placeholder="e.g. Product walkthrough" value={name}
          onChange={event => setName(event.target.value)} disabled={busy || Boolean(savedProject)} />
      </label>}
      <div className="field">Source video
        <label className={`drop-zone ${dragging ? 'dragging' : ''}`}
          onDragOver={event => { event.preventDefault(); if (!busy) setDragging(true) }}
          onDragLeave={() => setDragging(false)}
          onDrop={event => { event.preventDefault(); setDragging(false); choose(event.dataTransfer.files[0]) }}>
          <input type="file" aria-label="Select video" disabled={!runtime || busy}
            accept={runtime?.allowed_video_extensions.map(extension => `.${extension}`).join(',')}
            onChange={event => { choose(event.target.files?.[0]); event.target.value = '' }} />
          <span className="icon-tile"><UploadCloud size={24} /></span>
          <strong>{file ? file.name : 'Drop a video here or browse files'}</strong>
          <span>{file ? size(file.size) : runtime && `${runtime.allowed_video_extensions.map(ext => ext.toUpperCase()).join(', ')} · Up to ${runtime.max_upload_size_mb} MiB`}</span>
        </label>
      </div>
      {loading && !runtime && <Loading>Checking upload limits…</Loading>}
      {runtimeError && <Notice>{runtimeError} <button type="button" className="text-button" onClick={refresh}>Retry connection</button></Notice>}
      {error && <Notice>{error}</Notice>}
      {busy && <div className="upload-progress" role="status">
        {stage === 'uploading' && <progress max="100" value={progress} aria-label="Upload progress" />}
        <span>{stage === 'creating' ? 'Creating project…' : stage === 'queueing' ? 'Queueing transcription…' : progress === 100 ? 'Validating source video…' : `Uploading ${progress}%`}</span>
      </div>}
      <div className="button-row">
        <button className="button primary" disabled={busy || !runtime || !file || Boolean(file && runtime && validateFile(file, runtime))} type="submit">
          <AudioLines size={18} /> Upload and transcribe
        </button>
        {!project && <button className="button outline" disabled={busy || !runtime || !file || Boolean(file && runtime && validateFile(file, runtime))}
          type="submit" value="automatic">Upload for automatic dubbing</button>}
        {stage === 'uploading' && progress < 100 && <button className="button outline" type="button" onClick={() => controller.current?.abort()}>Cancel upload</button>}
        {!busy && savedProject && !project && <Link to={`/projects/${savedProject}`} className="button outline">Open project</Link>}
      </div>
    </form>
    <aside className="card upload-details">
      <h2>Project settings</h2>
      <dl><dt>Source language</dt><dd>English</dd><dt>Target language</dt><dd lang="ta">தமிழ் <span lang="en">· Tamil</span></dd>
        {runtime && <><dt>Video duration limit</dt><dd>{runtime.max_video_duration_seconds} seconds</dd></>}
      </dl>
      <RuntimeNote runtime={runtime} />
    </aside>
  </div>
}

export function PageHeader({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return <div className="section-heading page-heading"><div><h1>{title}</h1>{description && <p>{description}</p>}</div>{actions}</div>
}

export function NewProject() {
  return <div className="stack">
    <Link className="back-link" to="/projects"><ChevronLeft size={17} /> Projects</Link>
    <PageHeader title="New project" description="Upload an English-language video to generate a transcript on this computer." />
    <UploadForm />
  </div>
}
