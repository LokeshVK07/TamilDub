import { json, request } from '../api'
import type { Job } from '../api'

export const styles = {
  natural_spoken: 'Natural spoken Tamil', chennai_conversational: 'Chennai conversational',
  educational: 'Educational', professional: 'Professional', formal: 'Formal',
}
export const regions = { tamil_nadu_general: 'General Tamil Nadu', chennai: 'Chennai' }
export const policies = { natural: 'Natural mixing', prefer_tamil: 'Prefer Tamil', preserve_technical: 'Preserve technical terms' }
export const qualities = { standard: 'Standard', high: 'High', maximum: 'Maximum' }

export interface Profile {
  localization_style: keyof typeof styles
  regional_profile: keyof typeof regions
  code_switching_policy: keyof typeof policies
  quality_mode: keyof typeof qualities
}

export const defaultProfile: Profile = {
  localization_style: 'natural_spoken', regional_profile: 'tamil_nadu_general', code_switching_policy: 'natural', quality_mode: 'high',
}

export interface Readiness {
  ready: boolean
  source_transcript_version: number | null
  source_blocker: string | null
  provider_blocker: string | null
  key_configured: boolean
  available_budget_usd: string
}

export interface Estimate {
  estimate_id: string
  expires_at: number
  planned_requests: number
  max_estimated_requests: number
  estimated_input_tokens: number
  estimated_output_tokens: number
  upper_estimated_cost_usd: string | null
  available_budget_usd: string
  blocker: string | null
  can_authorize: boolean
  maximum_request_limit: number
}

export interface Consent {
  estimate_id: string
  approved_maximum_cost_usd: string
  spend_confirmed: boolean
  external_text_processing_confirmed: boolean
}

export interface Run {
  id: string
  project_id: string
  sequence: number
  source_version: number
  revision: number
  approved_revision: number | null
  profile: Profile
  status: 'draft' | 'partial' | 'approved' | 'auto_authorized' | 'stale'
  dependency_status: 'current' | 'source_changed' | 'glossary_changed'
  job: Job | null
  source_segment_count: number
  cache_hits: number
  run_glossary: Array<GlossaryInput & { id?: string; origin?: string }>
}
export interface Issue {
  code: string
  severity: 'critical' | 'major' | 'minor'
  explanation: string
  origin: string
  resolved: boolean
  resolution_note?: string
}

export interface Timing {
  estimated_duration_ms: number | null
  status: 'unknown' | 'fits_estimate' | 'possible_overrun'
}

export interface Cue {
  id: string
  position: number
  revision: number
  source: { id: string; source_text: string; start_ms: number; end_ms: number }
  draft: {
    tamil_text: string; subtitle_text: string; speech_text: string; emotion: string | null
    pronunciation_hints: Array<{ term: string; spoken_as: string; note: string }>
  }
  issues: Issue[]
  timing: Timing
  automatically_verified: boolean
  human_reviewed: boolean
  edited: boolean
}

export interface Usage {
  request_count: number
  input_tokens: number
  output_tokens: number
  estimated_cost_usd: string
  uncertain_usage_usd: string
  pending_reservations_usd: string
  estimated_total_usd: string
}

export interface DailyUsage extends Usage { utc_day: string; available_daily_budget_usd: string }

export interface QualityReport {
  translated_segments: number
  flagged_segments: number
  critical_issues: number
  major_issues: number
  minor_issues: number
  timing_risks: number
}

export interface GlossaryInput {
  english: string
  tamil: string
  pronunciation: string
  notes: string
  locked: boolean
}

export interface GlossaryTerm extends GlossaryInput { id: string; revision: number }
export interface Revision { revision: number; approval: 'draft' | 'approved'; created_at: number }
export interface Export {
  kind: string; id: string; filename: string; checksum: string; revision: number; historical: boolean;
}
export type OperationType = 'regenerate' | 'revalidate'
export interface Operation { expected_revision: number; segment_ids: string[]; instructions: string; use_current_glossary?: boolean }

export interface TranslationSettings {
  enabled: boolean; key_configured: boolean; provider_blocker: string | null; models: Record<string, string>
  job_budget_usd: string; daily_budget_usd: string; external_processing: string
}

const projectPath = (id: string) => `/projects/${id}`
const runPath = (id: string) => `/translations/${id}`

export const translations = {
  readiness: (id: string, signal?: AbortSignal) => request<Readiness>(`${projectPath(id)}/translation-readiness`, { signal }),
  estimate: (id: string, profile: Profile, version: number) =>
    request<Estimate>(`${projectPath(id)}/translation-estimate`, json('POST', { ...profile, source_transcript_version: version })),
  create: (id: string, profile: Profile, version: number, consent: Consent) =>
    request<Run>(`${projectPath(id)}/translations`, json('POST', { ...profile, source_transcript_version: version, ...consent })),
  history: (id: string, offset: number, signal?: AbortSignal) => request<Run[]>(`${projectPath(id)}/translations?offset=${offset}`, { signal }),
  run: (id: string, signal?: AbortSignal) => request<Run>(runPath(id), { signal }),
  segments: (id: string, signal?: AbortSignal) => request<{ revision: number; segments: Cue[] }>(`${runPath(id)}/segments`, { signal }),
  quality: (id: string, signal?: AbortSignal) => request<QualityReport>(`${runPath(id)}/quality`, { signal }),
  usage: (id: string, signal?: AbortSignal) => request<Usage>(`${runPath(id)}/usage`, { signal }),
  daily: (signal?: AbortSignal) => request<DailyUsage>('/usage/summary', { signal }),
  edit: (id: string, revision: number, body: { current_tamil_text: string } | { reviewed: boolean; resolution_note: string }) =>
    request<Cue>(`/translation-segments/${id}`, json('PATCH', { expected_revision: revision, ...body })),
  quoteOperation: (id: string, operation: OperationType, body: Operation) =>
    request<Estimate>(`${runPath(id)}/${operation}/estimate`, json('POST', body)),
  operation: (id: string, operation: OperationType, body: Operation, consent: Consent) =>
    request<Run>(`${runPath(id)}/${operation}`, json('POST', { ...body, ...consent })),
  approve: (id: string, revision: number) => request<Run>(`${runPath(id)}/approve`, json('POST', { expected_revision: revision })),
  artifacts: (id: string, revision: number | null, signal?: AbortSignal) =>
    request<Export[]>(`${runPath(id)}/artifacts${revision === null ? '' : `?revision=${revision}`}`, { signal }),
  revisions: (id: string, signal?: AbortSignal) => request<Revision[]>(`${runPath(id)}/revisions`, { signal }),
  glossary: (id: string, signal?: AbortSignal) => request<GlossaryTerm[]>(`${projectPath(id)}/glossary`, { signal }),
  addTerm: (id: string, body: GlossaryInput) => request<GlossaryTerm>(`${projectPath(id)}/glossary`, json('POST', body)),
  editTerm: (term: GlossaryTerm, body: GlossaryInput) =>
    request<GlossaryTerm>(`/glossary/${term.id}`, json('PATCH', { ...body, expected_revision: term.revision })),
  removeTerm: (term: GlossaryTerm) => request<void>(`/glossary/${term.id}?expected_revision=${term.revision}`, { method: 'DELETE' }),
  settings: (signal?: AbortSignal) => request<TranslationSettings>('/translation/settings', { signal }),
}

export const blockers: Record<string, string> = {
  SOURCE_NOT_APPROVED: 'Approve the English transcript to enable translation.',
  INVALID_SOURCE_SNAPSHOT: 'The approved English transcript could not be verified.',
  OPENAI_API_KEY_MISSING: 'Configure the OpenAI API key in the backend environment.',
  TRANSLATION_DISABLED: 'Translation is disabled in the backend environment.',
  TRANSLATION_BUDGET_REQUIRED: 'Set positive per-job and daily translation limits in the backend environment.',
  MODEL_NOT_CONFIGURED: 'Configure an OpenAI model for each translation role.',
  UNKNOWN_MODEL_PRICING: 'Configure input and output prices for the selected models.',
}

export const blockerText = (code: string) => blockers[code] ?? code.toLowerCase().replaceAll('_', ' ')
