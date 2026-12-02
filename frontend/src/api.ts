export type ProjectStatus =
  | 'created' | 'uploading' | 'uploaded' | 'queued' | 'processing' | 'needs_review'
  | 'transcript_ready' | 'transcript_approved' | 'no_speech' | 'failed' | 'cancelled' | 'deleting'

export interface Job {
  job_id: string
  project_id: string
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'
  stage: string
  progress: number
  attempt_count: number
  max_retries: number
  cancel_requested: boolean
  can_retry: boolean
  message: string
  error: { code: string; message: string } | null
}

export interface Project {
  id: string
  name: string
  status: ProjectStatus
  source_language: 'en'
  target_language: 'ta'
  original_filename: string | null
  duration_ms: number | null
  file_size_bytes: number | null
  width: number | null
  height: number | null
  video_codec: string | null
  audio_codec: string | null
  container_format: string | null
  selected_audio_stream: number | null
  transcript_version: number
  approved_transcript_version: number | null
  preview_warning: string | null
  created_at: string
  updated_at: string
}

export interface ProjectDetail extends Project {
  latest_job: Job | null
  media_metadata: {
    audio_offset_ms: number
    offset_verified: boolean
    frame_rate: number | null
    rotation: number | null
    browser_compatible: boolean
    audio_streams: Array<{ index: number; channels: number; sample_rate: number; tags: Record<string, string> }>
  } | null
}

export interface Segment {
  id: string
  segment_index: number
  revision: number
  start_ms: number
  end_ms: number
  original_text: string
  speaker_id?: string | null
  source_text: string
  review_status: 'pending' | 'reviewed' | 'approved'
  quality_flags: string[]
  source_text_fingerprint: string
}

export interface Transcript {
  project_id: string
  transcript_version: number
  approved_transcript_version: number | null
  status: ProjectStatus
  segments: Segment[]
}

export interface Artifact {
  id: string
  type: string
  version: number
  size_bytes: number
  checksum: string
  media_type: string
}

export interface Runtime {
  status: 'ready' | 'degraded'
  version: string
  database: boolean
  storage: boolean
  ffmpeg: boolean
  ffprobe: boolean
  worker: boolean
  model_prepared: boolean
  model: string
  device: string
  compute_type: string
  max_upload_size_mb: number
  max_video_duration_seconds: number
  allowed_video_extensions: string[]
}

export class ApiError extends Error {
  readonly code: string
  constructor(message: string, code = 'NETWORK_ERROR') {
    super(message)
    this.code = code
  }
}

const base = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')
export const url = (path: string) => base + path

function apiError(body: unknown) {
  if (body && typeof body === 'object' && 'error' in body && body.error &&
      typeof body.error === 'object' && 'message' in body.error && typeof body.error.message === 'string') {
    return new ApiError(body.error.message, 'code' in body.error ? String(body.error.code) : undefined)
  }
  return new ApiError('The local API could not complete the request. Check that the backend is running.')
}

export async function request<T>(path: string, init: RequestInit = {}, allowedStatus?: number): Promise<T> {
  const timeout = AbortSignal.timeout(15000)
  const signal = init.signal ? AbortSignal.any([init.signal, timeout]) : timeout
  let response: Response
  try {
    response = await fetch(url(path), { ...init, signal })
  } catch (error) {
    if (init.signal?.aborted) throw error
    throw new ApiError(timeout.aborted ? 'The local API took too long to respond.' : 'Could not connect to the local API.')
  }
  if (response.status === 204) return undefined as T
  const body: unknown = await response.json().catch(() => null)
  if ((!response.ok && response.status !== allowedStatus) || body === null) throw apiError(body)
  return body as T
}

export const json = (method: string, value: object): RequestInit => ({
  method, body: JSON.stringify(value), headers: { 'Content-Type': 'application/json' },
})

export const api = {
  runtime: (signal?: AbortSignal) => request<Runtime>('/ready', { signal }, 503),
  projects: (offset = 0, signal?: AbortSignal) => request<{ items: Project[]; total: number }>(`/projects?limit=25&offset=${offset}`, { signal }),
  project: (id: string, signal?: AbortSignal) => request<ProjectDetail>(`/projects/${id}`, { signal }),
  create: (name: string) => request<Project>('/projects', json('POST', { name, source_language: 'en', target_language: 'ta' })),
  delete: (id: string) => request<void>(`/projects/${id}`, { method: 'DELETE' }),
  transcribe: (id: string) => request<Job>(`/projects/${id}/transcribe`, { method: 'POST' }),
  cancel: (job: string) => request<Job>(`/jobs/${job}/cancel`, { method: 'POST' }),
  retry: (job: string) => request<Job>(`/jobs/${job}/retry`, { method: 'POST' }),
  transcript: (id: string, signal?: AbortSignal) => request<Transcript>(`/projects/${id}/segments`, { signal }),
  edit: (id: string, revision: number, change: { source_text: string } | { reviewed: boolean } | { speaker_id: string | null }) =>
    request<Segment>(`/segments/${id}`, json('PATCH', { revision, ...change })),
  approve: (id: string, transcript_version: number) =>
    request<Project>(`/projects/${id}/approve`, json('POST', { transcript_version })),
  artifacts: (id: string, signal?: AbortSignal) => request<Artifact[]>(`/projects/${id}/artifacts`, { signal }),
}

export function uploadVideo(id: string, file: File, progress: (value: number) => void, signal: AbortSignal) {
  return new Promise<Project>((resolve, reject) => {
    if (signal.aborted) {
      reject(new ApiError('Upload cancelled.', 'UPLOAD_CANCELLED'))
      return
    }
    const xhr = new XMLHttpRequest()
    const abort = () => xhr.abort()
    signal.addEventListener('abort', abort, { once: true })
    xhr.addEventListener('loadend', () => signal.removeEventListener('abort', abort), { once: true })
    xhr.upload.addEventListener('progress', (event) => {
      if (event.lengthComputable) progress(Math.round(event.loaded / event.total * 100))
    })
    xhr.addEventListener('load', () => {
      const body = xhr.response as unknown
      if (xhr.status >= 200 && xhr.status < 300 && body) resolve(body as Project)
      else reject(apiError(body))
    })
    xhr.addEventListener('error', () => reject(new ApiError('Upload interrupted. Check the local API and try again.')))
    xhr.addEventListener('abort', () => reject(new ApiError('Upload cancelled.', 'UPLOAD_CANCELLED')))
    xhr.addEventListener('timeout', () => reject(new ApiError('The upload timed out. Open the project to check whether it finished.')))
    const body = new FormData()
    body.append('file', file)
    xhr.open('POST', url(`/projects/${id}/upload`))
    xhr.responseType = 'json'
    xhr.timeout = 10 * 60 * 1000
    xhr.send(body)
  })
}

export const messageOf = (error: unknown) => error instanceof Error ? error.message : 'An unexpected error occurred.'
