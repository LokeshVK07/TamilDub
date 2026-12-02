import { useCallback, useEffect, useState } from 'react'
import { api, messageOf } from './api'
import type { ProjectDetail } from './api'

export function useResource<T>(loader: (signal: AbortSignal) => Promise<T>) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [revision, setRevision] = useState(0)
  const refresh = useCallback(() => setRevision(value => value + 1), [])
  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError('')
    loader(controller.signal).then(result => {
      if (!controller.signal.aborted) setData(result)
    }).catch(reason => {
      if (!controller.signal.aborted) setError(messageOf(reason))
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false)
    })
    return () => controller.abort()
  }, [loader, revision])
  return { data, setData, error, loading, refresh }
}

export function isActive(project?: ProjectDetail) {
  return project && ['queued', 'processing', 'uploading'].includes(project.status)
}

export function useProject(id: string) {
  const loader = useCallback((signal: AbortSignal) => api.project(id, signal), [id])
  const { data, setData, error, loading, refresh } = useResource(loader)
  const active = isActive(data)
  const [pollError, setPollError] = useState('')
  useEffect(() => {
    if (!active) return
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function poll() {
      let next = true
      try {
        const result = await api.project(id, controller.signal)
        if (!controller.signal.aborted) {
          setData(result)
          setPollError('')
          next = Boolean(isActive(result))
        }
      } catch (reason) {
        if (!controller.signal.aborted) setPollError(messageOf(reason))
      } finally {
        if (next && !controller.signal.aborted) timer = setTimeout(poll, 2000)
      }
    }
    timer = setTimeout(poll, 2000)
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [id, active, setData])
  return { data: data?.id === id ? data : undefined, error, loading, refresh, pollError: active ? pollError : '' }
}
