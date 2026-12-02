import { Activity, RefreshCw } from 'lucide-react'
import { useResource } from './hooks'
import { PageHeader } from './Projects'
import { blockerText, translations } from './translation/api'
import { Loading, Notice, runtimeLoader } from './ui'

export function Settings() {
  const { data, error, loading, refresh } = useResource(runtimeLoader)
  const provider = useResource(translations.settings)
  const usage = useResource(translations.daily)
  return <div className="stack">
    <PageHeader title="Settings" description="Local runtime, model and upload limits." actions={
      <button className="button outline compact" onClick={() => { refresh(); provider.refresh(); usage.refresh() }} disabled={loading}><RefreshCw size={17} /> Refresh</button>
    } />
    {error && <Notice>{error}</Notice>}
    {loading && !data && <Loading>Checking local services…</Loading>}
    {data && <>
      <div className="settings-grid">
        <section className="card metadata"><h2><Activity size={19} /> Runtime status</h2>
          <dl><dt>Application version</dt><dd>{data.version}</dd><dt>Backend</dt><dd>Connected</dd>
            <dt>Database</dt><dd>{data.database ? 'Ready' : 'Unavailable'}</dd><dt>Storage</dt><dd>{data.storage ? 'Ready' : 'Unavailable'}</dd>
            <dt>Worker</dt><dd>{data.worker ? 'Online' : 'Unavailable'}</dd><dt>FFmpeg</dt><dd>{data.ffmpeg ? 'Available' : 'Unavailable'}</dd>
            <dt>FFprobe</dt><dd>{data.ffprobe ? 'Available' : 'Unavailable'}</dd>
          </dl>
        </section>
        <section className="card metadata"><h2>Transcription and upload</h2>
          <dl><dt>Faster Whisper model</dt><dd>{data.model}</dd><dt>Model files</dt><dd>{data.model_prepared ? 'Prepared' : 'Preparation needed'}</dd>
            <dt>Inference device</dt><dd>{data.device.toUpperCase()}</dd><dt>Compute type</dt><dd>{data.compute_type.toUpperCase()}</dd>
            <dt>Upload limit</dt><dd>{data.max_upload_size_mb} MiB</dd><dt>Duration limit</dt><dd>{data.max_video_duration_seconds} seconds</dd>
            <dt>Formats</dt><dd>{data.allowed_video_extensions.map(ext => ext.toUpperCase()).join(', ')}</dd>
          </dl>
        </section>
      </div>
      <Notice tone="info">Edit the backend environment file to change settings, then restart the API and worker.
        {!data.model_prepared && <> From the backend directory, run <code>python -m scripts.download_models</code> in the project environment.</>}
      </Notice>
    </>}
    <section className="card translate-card">
      <h2>Tamil translation provider</h2>
      {(provider.error || usage.error) && <Notice>{provider.error || usage.error}</Notice>}
      {provider.data && <>
        {provider.data.provider_blocker && <Notice tone="info">{blockerText(provider.data.provider_blocker)}</Notice>}
        <dl className="translation-metrics">
          <div><dt>OpenAI key</dt><dd>{provider.data.key_configured ? 'Configured' : 'Missing'}</dd></div>
          <div><dt>Translation model</dt><dd>{provider.data.models.translate}</dd></div>
          <div><dt>Per-job cap</dt><dd>${provider.data.job_budget_usd} USD</dd></div>
          <div><dt>Daily cap</dt><dd>${provider.data.daily_budget_usd} USD</dd></div>
          {usage.data && <div><dt>Estimated UTC daily usage</dt><dd>${usage.data.estimated_total_usd} USD</dd></div>}
        </dl>
        <p className="muted">{provider.data.external_processing}</p>
      </>}
    </section>
  </div>
}
