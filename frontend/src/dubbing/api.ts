import { json, request } from '../api'
import type { Job } from '../api'

export type Background = 'dialogue_only' | 'outside_dialogue' | 'separated'
export type VoiceId = 'rasa-male' | 'rasa-female'
export interface VoiceChoice { id: VoiceId; name: string }
export interface Mix {
  background: Background
  dialogue_gain_db: number
  background_gain_db: number
  background_duck_db: number
  include_original_track: boolean
}
export interface DubRun {
  id: string
  project_id: string
  translation_id: string
  translation_revision: number
  revision: number
  status: 'draft' | 'speech_ready' | 'rendered' | 'approved' | 'stale'
  voice: string
  mix: Mix
  latest_job: Job | null
  current_render_id: string | null
  approved_render_id: string | null
}
export interface DubCue {
  id: string
  revision: number
  position: number
  cue: { start_ms: number; end_ms: number; speech_text: string; subtitle_text: string; source_text: string }
  artifact_id: string | null
  reviewed: boolean
  verification: { status?: string; recognized?: string; warning?: string; token_error_ratio?: number }
  speech_rate: number
  voice_override: VoiceId | null
  start_override_ms: number | null
  placement: { start_ms: number; available_ms: number; measured_duration_ms: number | null; speed: number; issue: string | null }
}
export interface DubRender {
  id: string
  sequence: number
  historical: boolean
  approved_at: number | null
  report: { warnings: string[]; loudness: { integrated_lufs: number; true_peak_dbtp: number };
    timeline: Array<{ segment_id: string; start_ms: number; end_ms: number }> }
  artifacts: Record<string, string>
}
export interface DubReadiness {
  enabled: boolean
  tts_ready: boolean
  tamil_asr_ready: boolean
  separation_ready: boolean
  voices: VoiceChoice[]
  busy: boolean
  translations: Array<{ id: string; sequence: number; revision: number; speakers: string[] }>
}
export const initialMix: Mix = {
  background: 'dialogue_only', dialogue_gain_db: 0, background_gain_db: -14, background_duck_db: -6, include_original_track: false,
}
export const backgroundNames: Record<Background, string> = {
  dialogue_only: 'Tamil dialogue only',
  outside_dialogue: 'Original audio outside dialogue',
  separated: 'Locally separated background',
}
const projectPath = (id: string) => `/projects/${id}/dubbing-runs`
const runPath = (id: string) => `/dubbing-runs/${id}`
export const dubbing = {
  readiness: (id: string, signal?: AbortSignal) => request<DubReadiness>(`/projects/${id}/dubbing-readiness`, { signal }),
  history: (id: string, signal?: AbortSignal) => request<DubRun[]>(projectPath(id), { signal }),
  create: (id: string, translation: {id: string; revision: number}, mix: Mix, voice: VoiceId, speakerVoices: Record<string, VoiceId>) => request<DubRun>(
    projectPath(id), json('POST', { translation_id: translation.id, expected_translation_revision: translation.revision, voice, mix, speaker_voices: speakerVoices }),
  ),
  run: (id: string, signal?: AbortSignal) => request<DubRun>(runPath(id), { signal }),
  segments: (id: string, signal?: AbortSignal) => request<DubCue[]>(`${runPath(id)}/segments`, { signal }),
  renders: (id: string, signal?: AbortSignal) => request<DubRender[]>(`${runPath(id)}/renders`, { signal }),
  edit: (cue: DubCue, changes: { speech_rate: number } | { start_override_ms: number | null } | { reviewed: boolean } | { voice_override: VoiceId | null }) =>
    request<DubRun>(`/speech-segments/${cue.id}`, json('PATCH', { expected_revision: cue.revision, ...changes })),
  regenerate: (cue: DubCue) => request<DubRun>(`/speech-segments/${cue.id}/regenerate`, json('POST', { expected_revision: cue.revision })),
  mix: (run: DubRun, mix: Mix) => request<DubRun>(`${runPath(run.id)}/mix-settings`, json('PATCH', { expected_revision: run.revision, mix })),
  render: (run: DubRun) => request<DubRun>(`${runPath(run.id)}/render`, json('POST', { expected_revision: run.revision })),
  revalidate: (run: DubRun) => request<DubRun>(`${runPath(run.id)}/revalidate`, json('POST', { expected_revision: run.revision })),
  approve: (run: DubRun, renderId: string, acknowledged: boolean) => request<DubRun>(`${runPath(run.id)}/approve`,
    json('POST', { expected_revision: run.revision, render_id: renderId, acknowledge_quality: acknowledged })),
}
