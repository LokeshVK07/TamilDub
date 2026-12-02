import { ChevronLeft, History, Languages } from 'lucide-react'
import { useCallback, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, messageOf } from '../api'
import { useResource } from '../hooks'
import { PageHeader } from '../Projects'
import { Loading, Notice } from '../ui'
import { blockerText, defaultProfile, policies, qualities, regions, styles, translations } from './api'
import type { Consent, Estimate, Profile } from './api'
import { CostConfirmation } from './CostConfirmation'
import { Glossary } from './Glossary'

export function TranslationSetup() {
  const { projectId = '' } = useParams()
  const navigate = useNavigate()
  const [profile, setProfile] = useState<Profile>(defaultProfile)
  const [estimate, setEstimate] = useState<Estimate>()
  const [offset, setOffset] = useState(0)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const loadProject = useCallback((signal: AbortSignal) => api.project(projectId, signal), [projectId])
  const loadReadiness = useCallback((signal: AbortSignal) => translations.readiness(projectId, signal), [projectId])
  const loadHistory = useCallback((signal: AbortSignal) => translations.history(projectId, offset, signal), [projectId, offset])
  const project = useResource(loadProject)
  const ready = useResource(loadReadiness)
  const history = useResource(loadHistory)
  const version = ready.data?.source_transcript_version
  const quote = async () => {
    if (!version) return
    setBusy(true)
    setProblem('')
    setEstimate(undefined)
    try { setEstimate(await translations.estimate(projectId, profile, version)) }
    catch (err) { setProblem(messageOf(err)); ready.refresh() }
    finally { setBusy(false) }
  }
  const start = async (consent: Consent) => {
    if (!version) return
    setBusy(true)
    setProblem('')
    try {
      const run = await translations.create(projectId, profile, version, consent)
      navigate(`/translations/${run.id}`)
    } catch (err) { setProblem(messageOf(err)); ready.refresh() }
    finally { setBusy(false) }
  }
  function update<K extends keyof Profile>(key: K, value: Profile[K]) {
    setProfile(current => ({ ...current, [key]: value }))
    setEstimate(undefined)
  }
  const error = project.error || ready.error || history.error || problem
  return <div className="stack translation-workspace">
    <Link className="back-link" to={`/projects/${projectId}`}><ChevronLeft size={17} /> Project details</Link>
    <PageHeader title="Tamil localisation" description={project.data?.name} />
    {error && <Notice>{error}</Notice>}
    {ready.loading && !ready.data && <Loading>Checking translation requirements…</Loading>}
    {ready.data?.source_blocker && <Notice tone="info">{blockerText(ready.data.source_blocker)}{' '}
      <Link to={`/projects/${projectId}/transcript`}>Open English transcript</Link></Notice>}
    {ready.data?.provider_blocker && <Notice tone="info">{blockerText(ready.data.provider_blocker)}{' '}
      <Link to="/settings">Open settings</Link></Notice>}
    <div className="translation-layout">
      <div className="stack">
        <section className="card translate-card">
          <div className="section-heading"><h2><Languages size={20} /> New translation</h2></div>
          <p className="muted">{version ? `Approved English source · version ${version}` : 'An approved English transcript is required.'}</p>
          <form className="translation-form" onSubmit={event => { event.preventDefault(); void quote() }}>
            <div className="translation-form-grid">
              <label className="field">Speaking style<select value={profile.localization_style} disabled={busy}
                onChange={event => update('localization_style', event.target.value as Profile['localization_style'])}>
                {Object.entries(styles).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
              </select></label>
              <label className="field">Regional profile<select value={profile.regional_profile} disabled={busy}
                onChange={event => update('regional_profile', event.target.value as Profile['regional_profile'])}>
                {Object.entries(regions).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
              </select></label>
              <label className="field">English terminology<select value={profile.code_switching_policy} disabled={busy}
                onChange={event => update('code_switching_policy', event.target.value as Profile['code_switching_policy'])}>
                {Object.entries(policies).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
              </select></label>
              <label className="field">Quality mode<select value={profile.quality_mode} disabled={busy}
                onChange={event => update('quality_mode', event.target.value as Profile['quality_mode'])}>
                {Object.entries(qualities).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
              </select></label>
            </div>
            <p className="muted">{{
              standard: 'Combined translation and localisation, followed by semantic review.',
              high: 'Separate localisation, semantic review, targeted correction and consistency checks.',
              maximum: 'High coverage plus targeted back-translation for flagged cues.',
            }[profile.quality_mode]}</p>
            <div className="button-row"><button className="button primary" disabled={busy || !version}>Estimate translation cost</button></div>
          </form>
        </section>
        {estimate && <CostConfirmation key={estimate.estimate_id} estimate={estimate} busy={busy} action="Queue Tamil translation" onConfirm={start} />}
        <section className="card translate-card">
          <h2><History size={20} /> Translation history</h2>
          {history.loading && !history.data && <Loading>Loading translation history…</Loading>}
          {!history.loading && !history.data?.length && <p>No translation runs yet.</p>}
          <ul className="translation-list">
            {history.data?.map(run => <li key={run.id}>
              <div><strong>Translation {run.sequence}</strong><p className="muted">English v{run.source_version} · {qualities[run.profile.quality_mode]} · {run.job?.status === 'queued' || run.job?.status === 'running' ? run.job.status : run.status}</p></div>
              <Link to={`/translations/${run.id}`} className="button outline compact">Open translation</Link>
            </li>)}
          </ul>
          {(offset > 0 || (history.data?.length ?? 0) >= 25) && <div className="button-row">
            <button className="button outline compact" disabled={offset === 0 || history.loading} onClick={() => setOffset(offset - 25)}>Previous</button>
            <button className="button outline compact" disabled={history.loading || (history.data?.length ?? 0) < 25} onClick={() => setOffset(offset + 25)}>Next</button>
          </div>}
        </section>
      </div>
      <Glossary projectId={projectId} onChange={() => { setEstimate(undefined); history.refresh() }} />
    </div>
  </div>
}
