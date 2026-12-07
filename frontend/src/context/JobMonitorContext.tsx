import {
  createContext, useCallback, useContext, useEffect, useMemo, useState,
  type ReactElement, type ReactNode,
} from 'react'
import api from '../api/client'
import { describeApiError } from '../utils/apiError'

interface TrackedJob {
  run_id: string
  poll: string
}

interface Progress {
  total: number | null
  scanned: number
  generated: number
  skipped: number
  failed: number
  current_event_id: string
  current_title: string
  updated_at: string
  logs: string[]
}

interface JobMonitorValue {
  job: TrackedJob | null
  status: string
  progress: Progress | null
  params: Record<string, unknown> | null
  error: string
  hidden: boolean
  trackJob: (job: TrackedJob) => void
  dismiss: () => void
  reopen: () => void
  cancel: () => Promise<void>
}

const JobMonitorContext = createContext<JobMonitorValue | null>(null)
const TERMINAL = ['done', 'failed', 'cancelled', 'interrupted']
// 取消请求发出后立即停止轮询：服务端会协作式结束任务，前端不再等待回执。
// 历史上 cancel_requested 不在终止态中，取消后仍持续轮询数千次。
const POLL_STOP = [...TERMINAL, 'cancel_requested']

export function JobMonitorProvider({ children }: { children: ReactNode }): ReactElement {
  const [job, setJob] = useState<TrackedJob | null>(null)
  const [status, setStatus] = useState('')
  const [progress, setProgress] = useState<Progress | null>(null)
  const [params, setParams] = useState<Record<string, unknown> | null>(null)
  const [error, setError] = useState('')
  const [hidden, setHidden] = useState(false)

  const trackJob = useCallback((next: TrackedJob) => {
    setJob(next)
    setStatus('running')
    setProgress(null)
    setParams(null)
    setError('')
    setHidden(false)
  }, [])

  const dismiss = useCallback(() => setHidden(true), [])
  const reopen = useCallback(() => setHidden(false), [])

  const cancel = useCallback(async () => {
    if (!job) return
    await api.post(`/api/v1/sync/jobs/${job.run_id}/cancel`)
    setStatus('cancel_requested')
  }, [job])

  // 刷新页面后找回仍在运行的任务
  useEffect(() => {
    api.get('/api/v1/sync/jobs', { params: { limit: 20 } })
      .then((response) => {
        const items = response.data.data.items as Array<{
          run_id: string; kind: string; status: string
        }>
        const active = items.find(
          (item) => item.kind === 'llm_summary'
            && ['queued', 'running', 'cancel_requested'].includes(item.status),
        )
        if (active) {
          setJob({
            run_id: active.run_id,
            poll: `/api/v1/sync/jobs/${active.run_id}`,
          })
          setStatus(active.status)
          setHidden(false)
        }
      })
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    if (!job || POLL_STOP.includes(status)) return
    let stopped = false
    let ticks = 0

    const poll = async () => {
      while (!stopped) {
        try {
          const response = await api.get(job.poll)
          const data = response.data.data
          setStatus(data.status)
          setProgress(data.progress || null)
          setParams(data.params || null)
          if (POLL_STOP.includes(data.status)) {
            window.setTimeout(() => setHidden(true), 30000)
            return
          }
        } catch (err: unknown) {
          const httpStatus = (err as { response?: { status?: number } })?.response?.status
          if (httpStatus === 401) {
            setError('登录已过期，请重新登录；任务仍在服务端继续运行')
            return
          }
          setError(describeApiError(err, '任务状态轮询失败，重试中'))
        }
        ticks += 1
        await new Promise((resolve) => setTimeout(resolve, ticks > 600 ? 5000 : 1000))
      }
    }

    void poll()
    return () => { stopped = true }
  }, [job, status])

  // 取消成功后短暂展示「取消中」，随后自动收起浮窗。
  useEffect(() => {
    if (status !== 'cancel_requested') return
    const timer = window.setTimeout(() => setHidden(true), 8000)
    return () => window.clearTimeout(timer)
  }, [status])

  useEffect(() => {
    document.body.classList.toggle('has-job-monitor', Boolean(job))
    return () => document.body.classList.remove('has-job-monitor')
  }, [job])

  const value = useMemo<JobMonitorValue>(() => ({
    job, status, progress, params, error, hidden,
    trackJob, dismiss, reopen, cancel,
  }), [job, status, progress, params, error, hidden, trackJob, dismiss, reopen, cancel])

  return (
    <JobMonitorContext.Provider value={value}>
      {children}
    </JobMonitorContext.Provider>
  )
}

export function useJobMonitor(): JobMonitorValue {
  const value = useContext(JobMonitorContext)
  if (!value) throw new Error('useJobMonitor 必须在 JobMonitorProvider 内使用')
  return value
}
