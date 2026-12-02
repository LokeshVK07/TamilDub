import { useCallback, useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api, json, messageOf, request, url } from './api'
import type { Job } from './api'
import { backgroundNames, initialMix } from './dubbing/api'
import type { Background, Mix, VoiceChoice, VoiceId } from './dubbing/api'
import { useResource } from './hooks'
import { PageHeader } from './Projects'
import { CostConfirmation } from './translation/CostConfirmation'
import { defaultProfile, qualities, styles } from './translation/api'
import type { Consent, Estimate, Profile } from './translation/api'
import { Loading, Notice } from './ui'

const stages = { english: 'English transcription', translation: 'Tamil translation', speech: 'Tamil speech', render: 'Video render' }
interface Configuration {
  profile: Profile
  mix: Mix
  voice: VoiceId
  allow_automatic_authorization: boolean
}
interface Workflow {
  stage: keyof typeof stages
  state: 'running' | 'source_review' | 'spend_review' | 'tamil_review' | 'model_required' | 'speech_review' | 'render_review' | 'complete' | 'failed' | 'stale'
  message: string
  config: Configuration
  translation_id: string | null
  dubbing_id: string | null
  render_id: string | null
  source_approval: string | null
  translation_approval: string | null
  render_approved: boolean
  artifacts: Record<string, string>
  job: Job | null
}

const initialConfiguration: Configuration = {
  profile: defaultProfile, mix: initialMix, voice: 'rasa-male', allow_automatic_authorization: false,
}

function WorkflowSetup({ configuration, setConfiguration, separated, voices, busy, start }: {
  configuration: Configuration; setConfiguration: (value: Configuration) => void
  separated: boolean; voices: VoiceChoice[]; busy: boolean; start: () => void
}) {
  const { profile, mix } = configuration
  return <form className="card translate-card translation-form" onSubmit={event => { event.preventDefault(); start() }}>
    <h2>Workflow settings</h2>
    <div className="translation-form-grid">
      <label className="field">Speaking style
        <select value={profile.localization_style} onChange={event => setConfiguration({
          ...configuration, profile: { ...profile, localization_style: event.target.value as Profile['localization_style'] },
        })} disabled={busy}>{Object.entries(styles).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select>
      </label>
      <label className="field">Quality mode
        <select value={profile.quality_mode} onChange={event => setConfiguration({
          ...configuration, profile: { ...profile, quality_mode: event.target.value as Profile['quality_mode'] },
        })} disabled={busy}>{Object.entries(qualities).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select>
      </label>
      <label className="field">Background sound
        <select value={mix.background} onChange={event => setConfiguration({
          ...configuration, mix: { ...mix, background: event.target.value as Background },
        })} disabled={busy}>{Object.entries(backgroundNames).map(([key, label]) =>
          <option key={key} value={key} disabled={key === 'separated' && !separated}>{label}</option>)}</select>
      </label>
      <label className="field">Tamil voice<select value={configuration.voice} disabled={busy}
        onChange={event => setConfiguration({ ...configuration, voice: event.target.value as VoiceId })}>
        {!voices.some(voice => voice.id === configuration.voice) && <option value={configuration.voice}>Selected voice needs preparation</option>}
        {voices.map(voice => <option key={voice.id} value={voice.id}>{voice.name}</option>)}
      </select></label>
    </div>
    <label className="check-label"><input type="checkbox" checked={configuration.allow_automatic_authorization}
      onChange={event => setConfiguration({ ...configuration, allow_automatic_authorization: event.target.checked })} disabled={busy} />
      Allow validated English and Tamil snapshots to continue automatically</label>
    <p className="muted">The workflow pauses for spending authorisation and issues that need review.</p>
    <div className="button-row"><button className="button primary" disabled={busy}>Start dubbing workflow</button></div>
  </form>
}

export function WorkflowPage() {
  const { projectId = '' } = useParams()
  const endpoint = `/projects/${projectId}/workflow`
  const load = useCallback(async (signal: AbortSignal) => {
    const [project, workflow, models] = await Promise.all([
      api.project(projectId, signal), request<Workflow | undefined>(endpoint, { signal }),
      request<{ separation_ready: boolean; voices: VoiceChoice[] }>('/dubbing/models', { signal }),
    ])
    return { project, workflow, models }
  }, [endpoint, projectId])
  const { data, error, loading, refresh } = useResource(load)
  const [configuration, setConfiguration] = useState(initialConfiguration)
  const [estimate, setEstimate] = useState<Estimate>()
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [restart, setRestart] = useState(false)
  const workflow = data?.workflow
  useEffect(() => {
    if (!workflow || ['complete', 'stale'].includes(workflow.state) || loading || busy) return
    const timer = setTimeout(refresh, 1800)
    return () => clearTimeout(timer)
  }, [workflow, loading, refresh, busy])
  async function act(operation: () => Promise<void>) {
    setBusy(true)
    setProblem('')
    try { await operation(); refresh() }
    catch (reason) { setProblem(messageOf(reason)) }
    finally { setBusy(false) }
  }
  const isActive = workflow?.job?.status === 'queued' || workflow?.job?.status === 'running'
  return <div className="stack translation-workspace">
    <Link className="back-link" to={`/projects/${projectId}`}>Project details</Link>
    <PageHeader title="Automatic dubbing" description={data?.project.name} />
    {(problem || error) && <Notice>{problem || error}</Notice>}
    {loading && !data && <Loading>Loading workflow…</Loading>}
    {data && (!workflow || restart) && <WorkflowSetup configuration={configuration} setConfiguration={setConfiguration}
      separated={data.models.separation_ready} voices={data.models.voices} busy={busy} start={() => void act(async () => {
        await request(endpoint + (restart ? '?restart=true' : ''), json('POST', configuration))
        setRestart(false)
        setEstimate(undefined)
      })} />}
    {workflow && !restart && <section className="card translate-card">
      <h2>{stages[workflow.stage]}</h2>
      <ol>{Object.entries(stages).map(([key, title]) =>
        <li key={key} aria-current={key === workflow.stage ? 'step' : undefined}>{title}</li>)}</ol>
      <p role="status">{workflow.message || workflow.job?.message || 'Waiting for the worker.'}</p>
      {isActive && <progress max={100} value={workflow.job?.progress} aria-label="Current stage progress" />}
      {workflow.source_approval && <p>English source {workflow.source_approval === 'approved' ? 'human approved' : 'automatically authorised'}.</p>}
      {workflow.translation_approval === 'auto_authorized' && <p>Tamil translation automatically authorised.</p>}
      {workflow.state === 'model_required' && <Link to="/settings">Open runtime settings</Link>}
      <div className="button-row">
        {workflow.state === 'source_review' && <Link className="button primary" to={`/projects/${projectId}/transcript`}>Review English transcript</Link>}
        {workflow.state === 'spend_review' && <button className="button primary" disabled={busy} onClick={() => void act(async () => {
          setEstimate(await request<Estimate>(`${endpoint}/estimate`, json('POST', {})))
        })}>Estimate translation cost</button>}
        {workflow.translation_id && <Link className="button outline" to={`/translations/${workflow.translation_id}`}>Open Tamil translation</Link>}
        {workflow.dubbing_id && <Link className="button outline" to={`/dubbing-runs/${workflow.dubbing_id}`}>Open dubbing studio</Link>}
        {workflow.job && isActive && <button className="button outline" disabled={busy || workflow.job.cancel_requested}
          onClick={() => void act(async () => { await api.cancel(workflow.job!.job_id) })}>Cancel job</button>}
        {workflow.job?.can_retry && workflow.state === 'failed' && <button className="button outline" disabled={busy}
          onClick={() => void act(async () => { await api.retry(workflow.job!.job_id) })}>Retry job</button>}
        {!isActive && ['complete', 'failed', 'stale', 'model_required'].includes(workflow.state) &&
          <button className="button outline" disabled={busy} onClick={() => { setConfiguration(workflow.config); setRestart(true) }}>Start a new run</button>}
      </div>
    </section>}
    {workflow?.state === 'spend_review' && estimate && !restart && <CostConfirmation key={estimate.estimate_id} estimate={estimate}
      automatic={workflow.config.allow_automatic_authorization} busy={busy} action="Authorise Tamil translation"
      onConfirm={(consent: Consent) => void act(async () => {
        await request(`${endpoint}/authorize`, json('POST', consent))
        setEstimate(undefined)
      })} />}
    {workflow?.render_id && !restart && <section className="card translate-card">
      <h2>Tamil video</h2>
      <p>{workflow.render_approved ? 'Human approved.' : workflow.state === 'complete' ? 'Automatically validated.' : 'Review required.'}</p>
      <video className="dub-render-video" controls preload="metadata" aria-label="Automatically dubbed video"
        src={url(`/renders/${workflow.render_id}/video`)}>
        <track kind="subtitles" src={url(`/renders/${workflow.render_id}/captions`)} srcLang="ta" label="தமிழ்" />
      </video>
      <div className="button-row">{Object.entries({ VIDEO: 'Dubbed MP4', SRT: 'Tamil SRT', VTT: 'Tamil WebVTT', QUALITY: 'Quality report' })
        .filter(([key]) => workflow.artifacts[key]).map(([key, label]) =>
          <a key={key} className="button outline" href={url(`/artifacts/${workflow.artifacts[key]}/download`)}>{label}</a>)}</div>
    </section>}
  </div>
}
