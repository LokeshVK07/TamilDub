import { Film } from 'lucide-react'
import { forwardRef, useImperativeHandle, useRef, useState } from 'react'
import { url } from './api'
import { Notice } from './ui'

export interface PlayerHandle { playInterval: (startMs: number, endMs: number) => Promise<void> }

export const VideoPlayer = forwardRef<PlayerHandle, { projectId: string; version: number; previewWarning?: string | null }>(
  function VideoPlayer({ projectId, version, previewWarning }, ref) {
    const video = useRef<HTMLVideoElement>(null)
    const end = useRef<number | null>(null)
    const videoUrl = url(`/projects/${projectId}/video`)
    const [failedSource, setFailedSource] = useState('')
    const failed = failedSource === videoUrl
    useImperativeHandle(ref, () => ({
      async playInterval(startMs, endMs) {
        const player = video.current
        if (!player || player.error) throw new Error('Video playback is unavailable.')
        end.current = endMs / 1000
        player.currentTime = startMs / 1000
        await player.play()
      },
    }), [])
    return <section className="card player">
      <h2><Film size={19} /> Video preview</h2>
      <video ref={video} src={videoUrl} controls playsInline preload="metadata" crossOrigin="anonymous"
        aria-label="Source video" onError={() => setFailedSource(videoUrl)} onLoadedData={() => setFailedSource('')}
        onTimeUpdate={event => {
          if (end.current !== null && event.currentTarget.currentTime >= end.current) {
            event.currentTarget.pause()
            end.current = null
          }
        }}>
        {version > 0 && <track kind="captions" srcLang="en" label="English" src={url(`/projects/${projectId}/subtitles?v=${version}`)} />}
      </video>
      {failed && <Notice>Preview playback is unavailable. <a href={url(`/projects/${projectId}/video?original=true`)}>Open the original video</a>.</Notice>}
      {previewWarning && !failed && <Notice tone="info">{previewWarning}</Notice>}
    </section>
  },
)
