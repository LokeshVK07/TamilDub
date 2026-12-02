import { ChevronLeft, Download, Mic, Play, SlidersHorizontal, Video } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, json, messageOf, url } from '../api'
import { useResource } from '../hooks'
import { PageHeader } from '../Projects'
import { Loading, Notice, time } from '../ui'
import { VideoPlayer } from '../VideoPlayer'
import { backgroundNames, dubbing, initialMix } from './api'
import type { Background, DubCue, DubRender, DubRun, Mix, VoiceChoice, VoiceId } from './api'

function MixFields({ mix, setMix, separated, disabled }: {
  mix: Mix; setMix: (value: Mix) => void; separated: boolean; disabled: boolean
}) {
  return <fieldset className="translation-form" disabled={disabled}>
    <label className="field">Background sound
      <select value={mix.background} onChange={event => setMix({ ...mix, background: event.target.value as Background })}>
        {Object.entries(backgroundNames).map(([key, name]) =>
          <option key={key} value={key} disabled={key === 'separated' && !separated}>{name}</option>)}
      </select>
    </label>
    {mix.background !== 'dialogue_only' && <p className="muted">Listen to the background before approval. It can contain residual English speech.</p>}
    <div className="translation-form-grid">
      <label className="field">Tamil dialogue gain (dB)
        <input type="number" min={-12} max={9} step={1} value={mix.dialogue_gain_db}
          onChange={event => setMix({ ...mix, dialogue_gain_db: Number(event.target.value) })} />
      </label>
      <label className="field">Background gain (dB)
        <input type="number" min={-36} max={0} step={1} value={mix.background_gain_db}
          disabled={mix.background === 'dialogue_only'} onChange={event => setMix({ ...mix, background_gain_db: Number(event.target.value) })} />
      </label>
      {mix.background === 'separated' && <label className="field">Background reduction under speech (dB)
        <input type="number" min={-24} max={0} step={1} value={mix.background_duck_db ?? -6}
          onChange={event => setMix({ ...mix, background_duck_db: Number(event.target.value) })} />
      </label>}
    </div>
    <label className="check-label"><input type="checkbox" checked={mix.include_original_track}
      onChange={event => setMix({ ...mix, include_original_track: event.target.checked })} /> Include original audio as a separate track</label>
  </fieldset>
}

function VoiceSample({ enabled, voice }: { enabled: boolean; voice: VoiceId }) {
  const [sample, setSample] = useState<Blob>()
  const [sampleUrl, setSampleUrl] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    if (!sample) return
    const address = URL.createObjectURL(sample)
    setSampleUrl(address)
    return () => URL.revokeObjectURL(address)
  }, [sample])
  async function preview() {
    setError('')
    try {
      const reply = await fetch(url('/dubbing/voices/preview'), json('POST', { voice }))
      if (!reply.ok) throw new Error((await reply.json()).error?.message ?? 'Voice preview was unavailable.')
      setSample(await reply.blob())
    } catch (err) { setError(messageOf(err)) }
  }
  return <>
    <div className="button-row"><button type="button" className="button outline compact" disabled={!enabled} onClick={preview}><Play size={16} /> Load voice sample</button></div>
    {error && <Notice>{error}</Notice>}
    {sampleUrl && <audio aria-label="Tamil voice sample" controls src={sampleUrl} />}
  </>
}

export function DubbingSetup() {
  const { projectId = '' } = useParams()
  const navigate = useNavigate()
  const load = useCallback(async (signal: AbortSignal) => {
    const [ready, previous, project] = await Promise.all([
      dubbing.readiness(projectId, signal), dubbing.history(projectId, signal), api.project(projectId, signal),
    ])
    return { ready, previous, project }
  }, [projectId])
  const { data, error, loading } = useResource(load)
  const [chosen, setChosen] = useState('')
  const [voice, setVoice] = useState<VoiceId>('rasa-male')
  const [speakerVoices, setSpeakerVoices] = useState<Record<string, VoiceId>>({})
  const [mix, setMix] = useState(initialMix)
  const [pending, setPending] = useState(false)
  const [problem, setProblem] = useState('')
  const translation = data?.ready.translations.find(item => item.id === chosen) ?? data?.ready.translations[0]
  const voices = data?.ready.voices ?? []
  const selectedVoice = voices.find(item => item.id === voice) ?? voices[0]
  async function start() {
    if (!translation || !selectedVoice || pending) return
    setPending(true)
    setProblem('')
    try { navigate(`/dubbing-runs/${(await dubbing.create(projectId, translation, mix, selectedVoice.id, speakerVoices)).id}`) }
    catch (err) { setProblem(messageOf(err)) }
    finally { setPending(false) }
  }
  return <div className="stack translation-workspace">
    <Link className="back-link" to={`/projects/${projectId}`}><ChevronLeft size={17} /> Project details</Link>
    <PageHeader title="Tamil dubbing" description={data?.project.name} />
    {(error || problem) && <Notice>{error || problem}</Notice>}
    {loading && !data && <Loading>Checking the approved script and local voice…</Loading>}
    {data && <>
      {!translation && <Notice tone="info">Approve a current Tamil translation first. <Link to={`/projects/${projectId}/translation`}>Open Tamil localisation</Link></Notice>}
      {!data.ready.tts_ready && <Notice tone="info">Prepare the local Tamil Piper voice with <code>scripts/prepare-dubbing.ps1</code>.</Notice>}
      {!data.ready.tamil_asr_ready && <Notice tone="info">Automatic Tamil recognition is unavailable. Generated cues will require listening review.</Notice>}
      <div className="translation-layout">
        <section className="card translate-card">
          <h2><Mic size={19} /> Generate Tamil speech</h2>
          <label className="field">Approved Tamil revision
            <select value={translation?.id ?? ''} onChange={event => { setChosen(event.target.value); setSpeakerVoices({}) }} disabled={!translation || pending}>
              {!translation && <option value="">No approved revision</option>}
              {data.ready.translations.map(item => <option key={item.id} value={item.id}>Translation {item.sequence}, revision {item.revision}</option>)}
            </select>
          </label>
          <label className="field">Default Tamil voice<select value={selectedVoice?.id ?? ''} disabled={pending || !selectedVoice}
            onChange={event => setVoice(event.target.value as VoiceId)}>
            {!selectedVoice && <option value="">No local voice prepared</option>}
            {voices.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></label>
          {selectedVoice && <VoiceSample key={selectedVoice.id} voice={selectedVoice.id} enabled />}
          {translation?.speakers.map(speaker => <label className="field" key={speaker}>Voice for {speaker}
            <select disabled={pending || !selectedVoice} value={speakerVoices[speaker] ?? ''} onChange={event => {
              const next = { ...speakerVoices }
              if (event.target.value) next[speaker] = event.target.value as VoiceId
              else delete next[speaker]
              setSpeakerVoices(next)
            }}>
              <option value="">Use default voice</option>
              {voices.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>)}
          <form className="translation-form" onSubmit={event => { event.preventDefault(); void start() }}>
            <MixFields mix={mix} setMix={setMix} separated={data.ready.separation_ready} disabled={pending} />
            <div className="button-row"><button className="button primary" disabled={pending || data.ready.busy || !data.ready.enabled || !translation || !data.ready.tts_ready}>Generate Tamil speech</button></div>
          </form>
        </section>
        <section className="card translate-card">
          <h2>Dubbing history</h2>
          {!data.previous.length && <p className="muted">No dubbing runs yet.</p>}
          <ul className="translation-list">{data.previous.map((run, index) => <li key={run.id}>
            <span>Run {data.previous.length - index} · {run.status.replaceAll('_', ' ')}</span>
            <Link className="button outline compact" to={`/dubbing-runs/${run.id}`}>Open run</Link>
          </li>)}</ul>
        </section>
      </div>
    </>}
  </div>
}

function CueCard({ row, runAction, disabled, voices }: {
  row: DubCue; runAction: (action: () => Promise<unknown>) => Promise<void>; disabled: boolean; voices: VoiceChoice[]
}) {
  const [rate, setRate] = useState(row.speech_rate)
  const [start, setStart] = useState(row.start_override_ms?.toString() ?? '')
  const problem = row.placement.issue === 'speech_overrun' ? 'Speech exceeds the cue window. Set a faster synthesis pace or adjust the start.' :
    row.placement.issue === 'invalid_placement' ? 'The start conflicts with the cue window or next cue.' :
    row.placement.issue === 'speech_missing' ? 'Speech needs to be generated.' : ''
  return <article className="bilingual-cue">
    <h3>Cue {row.position + 1} · {time(row.placement.start_ms, true)}</h3>
    <p className="muted">{row.cue.source_text}</p>
    <p lang="ta">{row.cue.speech_text}</p>
    {row.artifact_id && <audio aria-label={`Tamil speech cue ${row.position + 1}`} controls preload="none"
      src={url(`/speech-segments/${row.id}/audio?v=${row.revision}`)} />}
    <p className="muted">Window {row.placement.available_ms} ms{row.placement.measured_duration_ms !== null && ` · generated ${row.placement.measured_duration_ms} ms`}</p>
    {problem && <Notice tone="info">{problem}</Notice>}
    {row.verification.warning && <Notice tone="info">{row.verification.warning}</Notice>}
    {row.verification.recognized && <p lang="ta">ASR · {row.verification.recognized}</p>}
    <div className="translation-form-grid">
      <form onSubmit={event => { event.preventDefault(); void runAction(() => dubbing.edit(row, { speech_rate: rate })) }}>
        <label className="field">Synthesis pace<input type="number" step={.01} min={.8} max={1.25} value={rate}
          disabled={disabled} onChange={event => setRate(Number(event.target.value))} /></label>
        <button className="button outline compact" disabled={disabled || rate === row.speech_rate}>Save pace</button>
      </form>
      <form onSubmit={event => { event.preventDefault(); void runAction(() => dubbing.edit(row, { start_override_ms: start === '' ? null : Number(start) })) }}>
        <label className="field">Start override (ms)<input type="number" min={0} placeholder={String(row.cue.start_ms)} value={start}
          disabled={disabled} onChange={event => setStart(event.target.value)} /></label>
        <button className="button outline compact" disabled={disabled || start === (row.start_override_ms?.toString() ?? '')}>Save start</button>
      </form>
    </div>
    <div className="button-row">
      <label className="field">Cue voice<select value={row.voice_override ?? ''} disabled={disabled || !voices.length}
        onChange={event => void runAction(() => dubbing.edit(row, { voice_override: (event.target.value || null) as VoiceId | null }))}>
        <option value="">Use assigned voice</option>
        {row.voice_override && !voices.some(voice => voice.id === row.voice_override) && <option value={row.voice_override}>Voice needs preparation</option>}
        {voices.map(voice => <option key={voice.id} value={voice.id}>{voice.name}</option>)}
      </select></label>
      <button className="button outline compact" disabled={disabled} onClick={() => runAction(() => dubbing.regenerate(row))}>Regenerate cue</button>
      <button className="button outline compact" disabled={disabled || !row.artifact_id}
        onClick={() => runAction(() => dubbing.edit(row, { reviewed: !row.reviewed }))}>
        {row.reviewed ? 'Undo cue review' : 'Mark as reviewed'}</button>
    </div>
  </article>
}

const downloadLabels: Record<string, string> = {
  VIDEO: 'Dubbed MP4', TAMIL_AUDIO: 'Tamil mix WAV', DIALOGUE: 'Dialogue WAV', BACKGROUND: 'Background WAV',
  SRT: 'Tamil SRT', VTT: 'Tamil WebVTT', QUALITY: 'Quality report',
}
function RenderCard({ render, run, onAction, disabled }: {
  render: DubRender; run: DubRun; onAction: (action: () => Promise<unknown>) => Promise<void>; disabled: boolean
}) {
  const [ack, setAck] = useState(false)
  return <section className="card translate-card">
    <h2><Video size={18} /> Render {render.sequence} {render.historical ? '· Historical' : ''}</h2>
    <video className="dub-render-video" controls preload="metadata" aria-label="Dubbed Tamil video" src={url(`/renders/${render.id}/video`)}>
      <track kind="subtitles" src={url(`/renders/${render.id}/captions`)} srcLang="ta" label="தமிழ்" />
    </video>
    <p className="muted">{render.report.loudness.integrated_lufs} LUFS · {render.report.loudness.true_peak_dbtp} dBTP · {render.report.timeline.length} fitted cues</p>
    {render.report.warnings.map(warning => <Notice tone="info" key={warning}>{warning}</Notice>)}
    {!render.historical && run.approved_render_id !== render.id && <>
      {render.report.warnings.length > 0 && <label className="check-label"><input type="checkbox" checked={ack} disabled={disabled}
        onChange={event => setAck(event.target.checked)} /> I listened to the mix and reviewed its warnings</label>}
      <div className="button-row">
        <button className="button primary compact" disabled={disabled || render.report.warnings.length > 0 && !ack}
          onClick={() => onAction(() => dubbing.approve(run, render.id, ack))}>Approve render</button>
        <button className="button outline compact" disabled={disabled} onClick={() => onAction(() => dubbing.revalidate(run))}>Verify files and playback</button>
      </div>
    </>}
    <div className="button-row">{Object.entries(render.artifacts).map(([key, id]) =>
      <a className="button outline compact" key={key} href={url(`/artifacts/${id}/download`)}><Download size={15} /> {downloadLabels[key] ?? key}</a>)}</div>
  </section>
}

function RunWorkspace({ data, issue, pending, onAction }: {
  data: { run: DubRun; cues: DubCue[]; renders: DubRender[]; separated: boolean; voices: VoiceChoice[] };
  issue: string; pending: boolean; onAction: (action: () => Promise<unknown>) => Promise<void>;
}) {
  const { run, cues, renders } = data
  const [mix, setMix] = useState(run.mix)
  const [renderId, setRenderId] = useState('')
  const [flagged, setFlagged] = useState(false)
  const active = run.latest_job?.status === 'running' || run.latest_job?.status === 'queued'
  const disabled = pending || active || run.status === 'stale'
  const result = renders.find(item => item.id === renderId) ?? renders[0]
  return <div className="stack translation-workspace">
    <Link className="back-link" to={`/projects/${run.project_id}/dubbing`}><ChevronLeft size={17} /> Tamil dubbing</Link>
    <PageHeader title="Dubbing studio" description={`Tamil revision ${run.translation_revision} · ${run.status.replaceAll('_', ' ')}`} />
    {issue && <Notice>{issue}</Notice>}
    {run.status === 'stale' && <Notice tone="info">The approved source changed. Existing renders are historical.</Notice>}
    {run.latest_job && <section className="card translate-card">
      <h2>Processing</h2>
      <p role="status">{run.latest_job.error?.message ?? run.latest_job.message}</p>
      {active && <progress value={run.latest_job.progress} max={100} aria-label="Dubbing progress" />}
      <div className="button-row">
        {active && <button className="button outline compact" disabled={pending || run.latest_job.cancel_requested}
          onClick={() => onAction(() => api.cancel(run.latest_job!.job_id))}>Cancel</button>}
        {!active && run.latest_job.can_retry && run.status !== 'stale' && <button className="button outline compact" disabled={pending}
          onClick={() => onAction(() => api.retry(run.latest_job!.job_id))}>Retry</button>}
      </div>
    </section>}
    <div className="translation-studio-grid">
      <div className="stack">
        <VideoPlayer projectId={run.project_id} version={0} />
        <section className="card translate-card">
          <h2><SlidersHorizontal size={18} /> Mix and render</h2>
          <form className="translation-form" onSubmit={event => { event.preventDefault(); void onAction(() => dubbing.mix(run, mix)) }}>
            <MixFields mix={mix} setMix={setMix} separated={data.separated} disabled={disabled} />
            <div className="button-row"><button className="button outline compact" disabled={disabled}>Save mix settings</button></div>
          </form>
          <div className="button-row"><button className="button primary" disabled={disabled || !cues.length || cues.some(cue => cue.placement.issue)}
            onClick={() => onAction(() => dubbing.render(run))}>Render dubbed video</button></div>
        </section>
        {result && <>
          <label className="field">Render version<select value={result.id} onChange={event => setRenderId(event.target.value)}>
            {renders.map(item => <option key={item.id} value={item.id}>Render {item.sequence}{item.historical ? ' · historical' : ''}</option>)}
          </select></label>
          <RenderCard key={result.id} render={result} run={run} onAction={onAction} disabled={Boolean(disabled)} />
        </>}
      </div>
      <section className="card">
        <div className="bilingual-cue section-heading"><h2>Tamil speech cues</h2>
          <label className="check-label"><input type="checkbox" checked={flagged} onChange={event => setFlagged(event.target.checked)} /> Flagged only</label>
        </div>
        {cues.filter(cue => !flagged || cue.placement.issue || cue.verification.warning).map(row =>
          <CueCard key={`${row.id}:${row.revision}`} row={row} disabled={Boolean(disabled)} runAction={onAction} voices={data.voices} />)}
      </section>
    </div>
  </div>
}

export function DubbingStudio() {
  const { runId = '' } = useParams()
  const load = useCallback(async (signal: AbortSignal) => {
    const run = await dubbing.run(runId, signal)
    const [cues, renders, ready] = await Promise.all([
      dubbing.segments(runId, signal), dubbing.renders(runId, signal), dubbing.readiness(run.project_id, signal),
    ])
    return { run, cues, renders, separated: ready.separation_ready, voices: ready.voices }
  }, [runId])
  const { data, error, loading, refresh } = useResource(load)
  const [pending, setPending] = useState(false)
  const [problem, setProblem] = useState('')
  const job = data?.run.latest_job
  const isActive = job?.status === 'running' || job?.status === 'queued'
  useEffect(() => {
    if (!isActive || loading) return
    const id = setTimeout(refresh, 1800)
    return () => clearTimeout(id)
  }, [isActive, loading, refresh, data])
  async function action(operation: () => Promise<unknown>) {
    setPending(true)
    setProblem('')
    try { await operation(); refresh() }
    catch (err) { setProblem(messageOf(err)); refresh() }
    finally { setPending(false) }
  }
  if (!data) return error ? <Notice>{error}</Notice> : <Loading>Opening dubbing studio…</Loading>
  return <RunWorkspace key={runId} data={data} issue={problem || error} pending={pending || loading && !isActive} onAction={action} />
}
