import { useEffect, useRef, useState, type ReactElement } from 'react'
import {
  Alert, Box, Button, Chip, LinearProgress, Paper, Typography,
} from '@mui/material'
import { useNavigate } from 'react-router-dom'
import { useJobMonitor } from '../context/JobMonitorContext'

interface Position { x: number; y: number }

const STORAGE_KEY = 'jingwei.jobMonitor.position'

function loadPosition(): Position | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    return raw ? (JSON.parse(raw) as Position) : null
  } catch {
    return null
  }
}

export default function JobMonitorFab(): ReactElement | null {
  const navigate = useNavigate()
  const monitor = useJobMonitor()
  const [position, setPosition] = useState<Position | null>(loadPosition)
  const [hovered, setHovered] = useState(false)
  const [pinned, setPinned] = useState(false)
  const [showLogs, setShowLogs] = useState(false)
  const dragRef = useRef({ startX: 0, startY: 0, x: 0, y: 0, moved: false, active: false })
  const boxRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!monitor.job) return
    document.body.classList.add('has-job-monitor')
    return () => document.body.classList.remove('has-job-monitor')
  }, [monitor.job])

  if (!monitor.job) return null

  const progress = monitor.progress
  const running = !['done', 'failed', 'cancelled', 'interrupted', 'cancel_requested'].includes(monitor.status)
  const percent = progress?.total
    ? Math.min(100, Math.round((progress.generated / progress.total) * 100))
    : 0
  const expanded = !monitor.hidden && (hovered || pinned)

  const onPointerDown = (event: React.PointerEvent<HTMLDivElement>) => {
    if ((event.target as HTMLElement).closest('button')) return
    const rect = boxRef.current?.getBoundingClientRect()
    dragRef.current = {
      startX: event.clientX,
      startY: event.clientY,
      x: rect?.left ?? 24,
      y: rect?.top ?? 24,
      moved: false,
      active: true,
    }
    try {
      event.currentTarget.setPointerCapture(event.pointerId)
    } catch {
      // 合成事件或非活动指针无法捕获，拖拽仍可通过 ref 状态继续
    }
  }

  const onPointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    if (!dragRef.current.active) return
    const dx = event.clientX - dragRef.current.startX
    const dy = event.clientY - dragRef.current.startY
    if (Math.abs(dx) + Math.abs(dy) > 4) dragRef.current.moved = true
    const width = boxRef.current?.offsetWidth || 220
    const height = boxRef.current?.offsetHeight || 44
    setPosition({
      x: Math.max(8, Math.min(window.innerWidth - width - 8, dragRef.current.x + dx)),
      y: Math.max(300, Math.min(window.innerHeight - height - 8, dragRef.current.y + dy)),
    })
  }

  const onPointerUp = () => {
    if (!dragRef.current.active) return
    dragRef.current.active = false
    if (position) localStorage.setItem(STORAGE_KEY, JSON.stringify(position))
    if (dragRef.current.moved) {
      window.setTimeout(() => setPinned(false), 0)
      return
    }
    // 隐藏态圆点靠 pointerup 恢复：拖拽的 pointer capture 会吞掉子元素 click
    if (monitor.hidden) {
      monitor.reopen()
      setPinned(true)
    } else {
      setPinned((value) => !value)
    }
  }

  return (
    <Box
      ref={boxRef}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      sx={{
        position: 'fixed', zIndex: 1250,
        ...(position
          ? { left: position.x, top: position.y, right: 'auto', bottom: 'auto' }
          : { right: 24, bottom: 88 }),
        width: monitor.hidden ? 44 : (expanded ? 380 : 250),
        maxWidth: 'calc(100vw - 32px)',
        touchAction: 'none',
        userSelect: 'none',
      }}
    >
      {expanded && (
        <Paper
          sx={{
            p: 1.8, mb: 1, display: 'grid', gap: 1.2,
            boxShadow: 8, border: '1px solid', borderColor: 'divider',
          }}
        >
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Typography variant="subtitle2" sx={{ flexGrow: 1 }}>
              摘要生成任务
            </Typography>
            <Chip size="small" label={monitor.status} color={running ? 'primary' : 'default'} />
            <Button size="small" onClick={monitor.dismiss}>隐藏</Button>
          </Box>

          {monitor.error && <Alert severity="warning">{monitor.error}</Alert>}

          <LinearProgress variant={progress?.total ? 'determinate' : 'indeterminate'} value={percent} />
          <Typography variant="caption" color="text.secondary">
            {progress?.total
              ? `已生成 ${progress.generated} / ${progress.total}（${percent}%）`
              : `已生成 ${progress?.generated ?? 0} 条`}
          </Typography>

          <Box sx={{ display: 'flex', gap: 0.6, flexWrap: 'wrap' }}>
            <Chip size="small" variant="outlined" label={`扫描 ${progress?.scanned ?? 0}`} />
            <Chip size="small" variant="outlined" label={`跳过 ${progress?.skipped ?? 0}`} />
            <Chip size="small" variant="outlined" color={progress?.failed ? 'warning' : 'default'} label={`失败 ${progress?.failed ?? 0}`} />
          </Box>

          {progress?.current_title && (
            <Typography variant="caption" color="text.secondary" noWrap>
              当前：{progress.current_title}
            </Typography>
          )}

          <Button size="small" sx={{ justifySelf: 'start' }} onClick={() => setShowLogs((value) => !value)}>
            {showLogs ? '收起日志' : `日志（${progress?.logs?.length || 0}）`}
          </Button>
          {showLogs && (
            <Box
              component="pre"
              sx={{
                m: 0, p: 1, maxHeight: 140, overflow: 'auto',
                bgcolor: 'var(--jw-code-bg)', borderRadius: 1,
                fontFamily: 'monospace', fontSize: 11, lineHeight: 1.6,
                whiteSpace: 'pre-wrap', wordBreak: 'break-word',
              }}
            >
              {(progress?.logs || []).join('\n') || '暂无日志'}
            </Box>
          )}

          <Box sx={{ display: 'flex', gap: 1 }}>
            <Button
              size="small" disabled={!running}
              onClick={() => void monitor.cancel().catch(() => undefined)}
            >
              请求取消
            </Button>
            <Button size="small" onClick={() => navigate('/admin/llm')}>打开模型页</Button>
          </Box>
        </Paper>
      )}

      {monitor.hidden ? (
        <Paper
          role="button"
          aria-label="重新打开任务进度浮窗"
          title="任务仍在运行，点击重新打开进度浮窗"
          onClick={() => { if (!dragRef.current.moved) monitor.reopen() }}
          sx={{
            width: 44, height: 44, borderRadius: '50%',
            display: 'grid', placeItems: 'center',
            cursor: 'grab', boxShadow: 6, border: '1px solid', borderColor: 'divider',
            '&:active': { cursor: 'grabbing' },
          }}
        >
          <Box
            sx={{
              width: 10, height: 10, borderRadius: '50%',
              bgcolor: running ? 'primary.main' : 'text.secondary',
              animation: running ? 'jw-pulse 1.6s infinite' : 'none',
            }}
          />
        </Paper>
      ) : (
        <Paper
          sx={{
            px: 1.4, py: 0.9, display: 'flex', alignItems: 'center', gap: 1,
            cursor: 'grab', boxShadow: 6, border: '1px solid', borderColor: 'divider',
            '&:active': { cursor: 'grabbing' },
          }}
        >
          <Box
            sx={{
              width: 8, height: 8, borderRadius: '50%',
              bgcolor: running ? 'primary.main' : 'text.secondary',
              animation: running ? 'jw-pulse 1.6s infinite' : 'none',
            }}
          />
          <Typography variant="caption" sx={{ flexGrow: 1 }}>
            摘要 {progress?.generated ?? 0}{progress?.total ? `/${progress.total}` : ''}
          </Typography>
          <Typography variant="caption" color="text.secondary">{monitor.status}</Typography>
        </Paper>
      )}
    </Box>
  )
}
