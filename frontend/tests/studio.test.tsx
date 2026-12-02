import { act, fireEvent, render, renderHook, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { api } from '../src/api'
import type { Job, ProjectDetail, Runtime, Segment } from '../src/api'
import { useProject } from '../src/hooks'
import { JobProgress } from '../src/ProjectDetail'
import { validateFile } from '../src/Projects'
import { SegmentCard } from '../src/TranscriptPage'
import { EmptyProjects, time } from '../src/ui'

const runtime: Runtime = {
  status: 'ready', version: '0.1.0', database: true, storage: true, ffmpeg: true, ffprobe: true, worker: true,
  model_prepared: true, model: 'small.en', device: 'cpu', compute_type: 'int8',
  max_upload_size_mb: 1, max_video_duration_seconds: 300, allowed_video_extensions: ['mp4', 'mov'],
}
const job: Job = {
  job_id: 'job', project_id: 'project', status: 'running', stage: 'transcribing', progress: 48,
  attempt_count: 1, max_retries: 2, cancel_requested: false, can_retry: false, error: null, message: 'Recognising English dialogue',
}
const segment: Segment = {
  id: 'fixture', segment_index: 0, revision: 1, start_ms: 1200, end_ms: 2700,
  source_text: 'Original text.', original_text: 'Original text.', quality_flags: ['LOW_WORD_PROBABILITY'],
  review_status: 'pending', source_text_fingerprint: 'fixture',
}

describe('Studio', () => {
  it('links the empty projects state to the upload workflow', () => {
    render(<MemoryRouter><EmptyProjects /></MemoryRouter>)
    expect(screen.getByRole('heading', { name: 'No projects yet' })).toBeVisible()
    expect(screen.getByRole('link', { name: 'Create a project' })).toHaveAttribute('href', '/projects/new')
  })

  it('checks the actual configured upload limits', () => {
    expect(validateFile(new File(['a'], 'CLIP.MP4'), runtime)).toBe('')
    expect(validateFile(new File(['a'], 'clip.webm'), runtime)).toMatch(/supported/)
    expect(validateFile(new File([], 'clip.mp4'), runtime)).toMatch(/empty/)
    expect(validateFile(new File([new Uint8Array(1024 ** 2 + 1)], 'club.mov'), runtime)).toMatch(/1 MiB/)
  })

  it('renders measured speech progress and indeterminate model loading', () => {
    const { rerender } = render(<JobProgress job={job} />)
    expect(screen.getByRole('progressbar')).toHaveAttribute('value', '48')
    expect(screen.getByText('Recognising English dialogue')).toBeVisible()
    rerender(<JobProgress job={{ ...job, stage: 'preparing_model', progress: 35, message: 'Loading Faster Whisper' }} />)
    expect(screen.getByRole('progressbar')).not.toHaveAttribute('value')
    rerender(<JobProgress job={{ ...job, status: 'cancelled', stage: 'cancelled', message: 'Processing cancelled' }} />)
    expect(screen.queryByRole('progressbar')).not.toBeInTheDocument()
  })

  it('polls active projects and stops after a terminal state', async () => {
    vi.useFakeTimers()
    const fixture: ProjectDetail = {
      id: 'fixture', name: 'Project', status: 'processing', source_language: 'en', target_language: 'ta',
      original_filename: 'clip.mp4', duration_ms: 1000, file_size_bytes: 1024, width: 160, height: 90,
      video_codec: 'h264', audio_codec: 'aac', container_format: 'mp4', selected_audio_stream: 1,
      transcript_version: 0, approved_transcript_version: null, preview_warning: null,
      created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
      latest_job: job, media_metadata: null,
    }
    const fetchProject = vi.spyOn(api, 'project')
      .mockResolvedValueOnce(fixture)
      .mockResolvedValueOnce({ ...fixture, status: 'transcript_ready', transcript_version: 1 })
    try {
      const view = renderHook(() => useProject('fixture'))
      await act(async () => { await Promise.resolve() })
      expect(view.result.current.data?.status).toBe('processing')
      await act(async () => { await vi.advanceTimersByTimeAsync(2000) })
      expect(view.result.current.data?.status).toBe('transcript_ready')
      await act(async () => { await vi.advanceTimersByTimeAsync(6000) })
      expect(fetchProject).toHaveBeenCalledTimes(2)
      view.unmount()
      expect(vi.getTimerCount()).toBe(0)
    } finally {
      fetchProject.mockRestore()
      vi.useRealTimers()
    }
  })

  it('shows warnings with accessible seek, edit, save and review actions', async () => {
    const actions = { onChange: vi.fn(), onSave: vi.fn(), onReview: vi.fn(), onPlay: vi.fn(), onReload: vi.fn() }
    const user = userEvent.setup()
    const view = render(<SegmentCard segment={segment} busy={false} conflict={false} {...actions} />)
    expect(screen.getByLabelText('Quality warnings')).toHaveTextContent('low word probability')
    await user.click(screen.getByRole('button', { name: 'Play segment 1' }))
    await user.click(screen.getByRole('button', { name: 'Mark reviewed' }))
    expect(actions.onPlay).toHaveBeenCalledOnce()
    expect(actions.onReview).toHaveBeenCalledOnce()
    fireEvent.change(screen.getByRole('textbox', { name: 'Segment 1 English dialogue' }), { target: { value: 'Edited' } })
    expect(actions.onChange).toHaveBeenCalledWith('Edited')
    view.rerender(<SegmentCard segment={segment} draft="Edited" busy={false} conflict={false} {...actions} />)
    expect(screen.getByRole('button', { name: 'Mark reviewed' })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(actions.onSave).toHaveBeenCalledOnce()
    view.rerender(<SegmentCard segment={segment} draft="Edited" busy={false} conflict {...actions} />)
    expect(screen.getByRole('alert')).toHaveTextContent('Your draft is retained')
    await user.click(screen.getByRole('button', { name: 'Reload revision' }))
    expect(actions.onReload).toHaveBeenCalledOnce()
    expect(time(123456, true)).toBe('02:03.456')
  })
})
