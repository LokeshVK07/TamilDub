import { AlertCircle, AudioLines, CheckCircle2, Film, LoaderCircle, Plus, Settings2, X } from 'lucide-react'
import { useEffect, useRef } from 'react'
import type { ReactNode } from 'react'
import { Link, NavLink, Outlet } from 'react-router-dom'
import { api } from './api'
import type { ProjectStatus, Runtime } from './api'

export const runtimeLoader = (signal: AbortSignal) => api.runtime(signal)

export const STATUS: Record<ProjectStatus, string> = {
  created: 'Awaiting video', uploading: 'Uploading', uploaded: 'Ready to transcribe', queued: 'Queued',
  processing: 'Processing', needs_review: 'Needs review', transcript_ready: 'Ready for approval',
  transcript_approved: 'Approved', no_speech: 'No speech detected', failed: 'Failed',
  cancelled: 'Cancelled', deleting: 'Deletion pending',
}

export const formatDate = (date: string) => new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(new Date(date))
export const size = (bytes: number) => bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MiB` : `${Math.ceil(bytes / 1024)} KiB`

export function time(ms: number, precise = false) {
  const total = Math.floor(ms / 1000)
  const minutes = Math.floor(total / 60)
  const seconds = String(total % 60).padStart(2, '0')
  return `${String(minutes).padStart(2, '0')}:${seconds}${precise ? `.${String(ms % 1000).padStart(3, '0')}` : ''}`
}

export function Status({ status }: { status: ProjectStatus }) {
  return <span className={`status status-${status}`}><span aria-hidden="true" />{STATUS[status]}</span>
}

export function Notice({ children, tone = 'error' }: { children: ReactNode; tone?: 'error' | 'info' | 'success' }) {
  return <div className={`notice ${tone}`} role={tone === 'error' ? 'alert' : 'status'}>
    {tone === 'success' ? <CheckCircle2 size={18} /> : <AlertCircle size={18} />}<div>{children}</div>
  </div>
}

export function Loading({ children = 'Loading…' }: { children?: ReactNode }) {
  return <div className="loading" role="status"><LoaderCircle size={19} className="spin" />{children}</div>
}

export function EmptyProjects() {
  return <div className="empty"><div className="icon-tile"><Film size={25} /></div>
    <h3>No projects yet</h3><p>Upload an English video to create your first transcript.</p>
    <Link className="button outline" to="/projects/new"><Plus size={16} /> Create a project</Link>
  </div>
}

export function RuntimeNote({ runtime }: { runtime?: Runtime }) {
  if (!runtime || (runtime.worker && runtime.model_prepared)) return null
  return <Notice tone="info">
    {!runtime.worker ? 'Start the local worker to process queued projects. ' : ''}
    {!runtime.model_prepared ? `Prepare the ${runtime.model} model before starting transcription. ` : ''}
    <Link to="/settings">View runtime settings</Link>
  </Notice>
}

export function Confirm({ heading, children, action, busy, onCancel, onConfirm }: {
  heading: string; children: ReactNode; action: string; busy?: boolean; onCancel: () => void; onConfirm: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => { if (!dialog.current?.open) dialog.current?.showModal() }, [])
  return <dialog ref={dialog} className="dialog" aria-labelledby="dialog-title" onCancel={event => {
    event.preventDefault()
    if (!busy) onCancel()
  }}>
    <div className="section-heading"><h2 id="dialog-title">{heading}</h2>
      <button className="icon-button" aria-label="Close dialog" disabled={busy} onClick={onCancel}><X size={20} /></button>
    </div>
    <div className="dialog-body">{children}</div>
    <div className="button-row end">
      <button className="button outline" autoFocus disabled={busy} onClick={onCancel}>Cancel</button>
      <button className="button danger" disabled={busy} onClick={onConfirm}>{action}</button>
    </div>
  </dialog>
}

export function Layout() {
  return <div className="app-shell">
    <a className="skip" href="#main-content">Skip to content</a>
    <aside className="sidebar">
      <Link className="brand" to="/" aria-label="TamilDub home">
        <span className="brand-icon"><AudioLines size={23} strokeWidth={2.1} /></span>
        <span><strong><span lang="ta">தமிழ்</span>Dub</strong><small>LOCALISATION STUDIO</small></span>
      </Link>
      <nav aria-label="Workspace">
        <span className="nav-label">WORKSPACE</span>
        <NavLink end to="/"><Film size={19} /> <span>Studio overview</span></NavLink>
        <NavLink end to="/projects"><Film size={19} /> <span>Projects</span></NavLink>
        <NavLink to="/settings"><Settings2 size={19} /> <span>Settings</span></NavLink>
      </nav>
      <div className="sidebar-bottom"><span className="local-mark" aria-hidden="true" /><div><strong>Local workspace</strong><small>English → Tamil</small></div></div>
    </aside>
    <div className="workspace">
      <header className="topbar"><Link to="/" className="breadcrumb"><AudioLines size={17} /> TamilDub Studio</Link>
        <Link className="button primary compact" to="/projects/new"><Plus size={17} /> New project</Link>
      </header>
      <main className="main" id="main-content" tabIndex={-1}><Outlet /></main>
    </div>
  </div>
}
