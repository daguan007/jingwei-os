import { useEffect, useState, type ReactElement } from 'react'
import {
  Alert, Box, Button, Checkbox, Chip, FormControlLabel, MenuItem, Paper,
  Select, TextField, Tooltip, Typography,
} from '@mui/material'
import api from '../api/client'
import GuideNote from '../components/GuideNote'
import AdminSubNav from '../components/AdminSubNav'

interface ReviewItem {
  item_id: string
  item_type: string
  ref_id: string
  reason: string
  confidence: number
  evidence_quote: string
  source_url: string
  payload: string | null
}

const PAGE_SIZE = 100

export default function ReviewPage(): ReactElement {
  const [items, setItems] = useState<ReviewItem[]>([])
  const [total, setTotal] = useState(0)
  const [offset, setOffset] = useState(0)
  const [itemType, setItemType] = useState('')
  const [reason, setReason] = useState('')
  const [minConf, setMinConf] = useState('')
  const [maxConf, setMaxConf] = useState('')
  const [checked, setChecked] = useState<Set<string>>(new Set())
  const [selected, setSelected] = useState<ReviewItem | null>(null)
  const [role, setRole] = useState('')
  const [roleTier, setRoleTier] = useState('参与')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const load = async () => {
    setBusy(true)
    try {
      const params: Record<string, string | number> = {
        limit: PAGE_SIZE, offset, item_type: itemType, reason,
      }
      if (minConf !== '') params.min_confidence = Number(minConf)
      if (maxConf !== '') params.max_confidence = Number(maxConf)
      const response = await api.get('/api/v1/review', { params })
      setItems(response.data.data.items)
      setTotal(response.data.data.total ?? 0)
      setChecked(new Set())
    } catch {
      setError('复核队列加载失败（需要 editor 权限）')
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => { void load() }, [offset, itemType, reason, minConf, maxConf])

  const decide = async (decision: 'accepted' | 'rejected') => {
    if (!selected) return
    setError('')
    try {
      await api.post(`/api/v1/review/${selected.item_id}/decision`, {
        decision,
        role: decision === 'accepted' ? role : '',
        role_tier: decision === 'accepted' ? roleTier : '',
      })
      setMessage(`已${decision === 'accepted' ? '接受' : '拒绝'}：${selected.reason}`)
      setSelected(null)
      setRole('')
      await load()
    } catch {
      setError('复核决策提交失败')
    }
  }

  const batch = async (decision: 'accepted' | 'rejected', useRule: boolean, limit = 500) => {
    setError('')
    setBusy(true)
    try {
      const payload: Record<string, unknown> = { decision, limit }
      if (useRule) {
        Object.assign(payload, {
          item_type: itemType, reason,
          min_confidence: minConf === '' ? null : Number(minConf),
          max_confidence: maxConf === '' ? null : Number(maxConf),
        })
      } else {
        payload.item_ids = [...checked]
      }
      const response = await api.post('/api/v1/review/batch', payload)
      const data = response.data.data
      setMessage(
        `批量${decision === 'accepted' ? '接受' : '拒绝'}完成：处理 ${data.accepted} 条，跳过 ${data.skipped} 条`,
      )
      await load()
    } catch {
      setError('批量裁决失败')
    } finally {
      setBusy(false)
    }
  }

  const toggle = (itemId: string) => {
    setChecked((prev) => {
      const next = new Set(prev)
      if (next.has(itemId)) next.delete(itemId)
      else next.add(itemId)
      return next
    })
  }

  const allChecked = items.length > 0 && items.every((item) => checked.has(item.item_id))

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2, flexWrap: 'wrap' }}>
        <Typography variant="h1">复核工作台</Typography>
        <Typography variant="body2" color="text.secondary">
          待复核 {total.toLocaleString()} 条 · 当前页 {items.length} 条 · 已勾选 {checked.size} 条
        </Typography>
      </Box>
      <AdminSubNav />
      <GuideNote title="复核队列的来源与去向" items={[
        '宽正则角色句式、未归因人名、弱关联边等无法高置信自动入库的证据进入本队列。',
        '名册命中且句式明确的角色会自动生成，无需复核；此处处理的是其余低置信项。',
        '“接受并写回”会把草稿写入正式表；已决项不可重复或反向裁决。批量操作会写审计日志。',
        '只有确认后的事件才进入正式事件库并可用于摘要与报告引用；拒绝的条目保留原因以便追溯。',
        '导出走 GET /api/v1/export，需 confirm=true；导出前建议先完成复核，避免草稿数据外泄。',
      ]} />
      {error && <Alert severity="error">{error}</Alert>}
      {message && <Alert severity="success" onClose={() => setMessage('')}>{message}</Alert>}

      <Paper sx={{ p: 1.5, display: 'flex', gap: 1.2, alignItems: 'center', flexWrap: 'wrap' }}>
        <Select
          value={itemType} onChange={(e) => { setItemType(e.target.value); setOffset(0) }}
          size="small" displayEmpty sx={{ minWidth: 150 }}
        >
          <MenuItem value="">全部类型</MenuItem>
          <MenuItem value="participant">人物角色</MenuItem>
          <MenuItem value="person">人物</MenuItem>
          <MenuItem value="event">事件</MenuItem>
          <MenuItem value="relation">关联边</MenuItem>
        </Select>
        <TextField
          size="small" label="原因关键词" value={reason}
          onChange={(e) => { setReason(e.target.value); setOffset(0) }}
          sx={{ minWidth: 180 }}
        />
        <TextField
          size="small" label="置信度≥" value={minConf}
          onChange={(e) => { setMinConf(e.target.value); setOffset(0) }}
          sx={{ width: 110 }}
        />
        <TextField
          size="small" label="置信度≤" value={maxConf}
          onChange={(e) => { setMaxConf(e.target.value); setOffset(0) }}
          sx={{ width: 110 }}
        />
        <Button size="small" disabled={busy} onClick={() => void load()}>筛选</Button>
        <Box sx={{ flexGrow: 1 }} />
        <Button size="small" disabled={offset === 0} onClick={() => setOffset((v) => Math.max(0, v - PAGE_SIZE))}>上一页</Button>
        <Typography variant="caption">{Math.floor(offset / PAGE_SIZE) + 1} / {Math.max(1, Math.ceil(total / PAGE_SIZE))}</Typography>
        <Button size="small" disabled={offset + PAGE_SIZE >= total} onClick={() => setOffset((v) => v + PAGE_SIZE)}>下一页</Button>
      </Paper>

      <Paper sx={{ p: 1.5, display: 'flex', gap: 1.2, alignItems: 'center', flexWrap: 'wrap' }}>
        <FormControlLabel
          control={
            <Checkbox
              size="small"
              checked={allChecked}
              onChange={(e) => {
                setChecked(e.target.checked ? new Set(items.map((i) => i.item_id)) : new Set())
              }}
            />
          }
          label="全选当前页"
        />
        <Tooltip title="仅处理勾选的条目">
          <span>
            <Button size="small" variant="contained" disabled={busy || checked.size === 0} onClick={() => void batch('accepted', false)}>
              接受勾选（{checked.size}）
            </Button>
          </span>
        </Tooltip>
        <Button size="small" color="error" disabled={busy || checked.size === 0} onClick={() => void batch('rejected', false)}>
          拒绝勾选
        </Button>
        <Box sx={{ flexGrow: 1 }} />
        <Tooltip title="按当前筛选条件批量处理最多 500 条，无需逐条点击">
          <span>
            <Button size="small" variant="outlined" disabled={busy} onClick={() => void batch('accepted', true)}>
              按筛选批量接受 500
            </Button>
          </span>
        </Tooltip>
        <Button size="small" variant="outlined" color="warning" disabled={busy} onClick={() => void batch('rejected', true)}>
          按筛选批量拒绝 500
        </Button>
      </Paper>

      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '380px minmax(0,1fr)' }, gap: 2 }}>
        <Paper sx={{ maxHeight: 660, overflow: 'auto' }}>
          {items.map((item) => (
            <Box key={item.item_id} sx={{ display: 'flex', alignItems: 'flex-start', gap: 0.5, px: 1, py: 1, borderBottom: '1px solid var(--jw-divider)' }}>
              <Checkbox size="small" checked={checked.has(item.item_id)} onChange={() => toggle(item.item_id)} />
              <Box onClick={() => { setSelected(item); setRole('') }} sx={{ flexGrow: 1, minWidth: 0, cursor: 'pointer', bgcolor: selected?.item_id === item.item_id ? 'action.selected' : undefined, px: 0.5, borderRadius: 1 }}>
                <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                  <Chip size="small" label={item.item_type} />
                  <Typography variant="body2" sx={{ flexGrow: 1 }}>{item.reason}</Typography>
                  <Typography variant="caption" color="text.secondary">{item.confidence?.toFixed(2)}</Typography>
                </Box>
                <Typography variant="caption" color="text.secondary">{item.evidence_quote?.slice(0, 110)}</Typography>
              </Box>
            </Box>
          ))}
          {!items.length && <Typography sx={{ p: 2 }} variant="body2" color="text.secondary">暂无待复核项</Typography>}
        </Paper>
        <Paper sx={{ p: 2.5, minHeight: 660 }}>
          {selected ? (
            <>
              <Typography variant="h5" gutterBottom>{selected.reason}</Typography>
              <Typography variant="caption" color="text.secondary">
                类型：{selected.item_type} · 置信度 {selected.confidence?.toFixed(2)} · 关联 {selected.ref_id}
              </Typography>
              <Typography variant="body2" sx={{ mt: 2, p: 2, bgcolor: 'var(--jw-code-bg)', borderRadius: 2 }}>
                {selected.evidence_quote}
              </Typography>
              {selected.payload && (
                <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1, wordBreak: 'break-all' }}>
                  载荷：{selected.payload}
                </Typography>
              )}
              {selected.source_url && (
                <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1, wordBreak: 'break-all' }}>
                  来源：{selected.source_url}
                </Typography>
              )}
              <Box sx={{ display: 'flex', gap: 1.5, mt: 3, flexWrap: 'wrap' }}>
                <TextField label="确认角色（可选）" value={role} onChange={(e) => setRole(e.target.value)} size="small" />
                <Select value={roleTier} onChange={(e) => setRoleTier(e.target.value)} size="small">
                  <MenuItem value="主责">主责</MenuItem>
                  <MenuItem value="协同">协同</MenuItem>
                  <MenuItem value="参与">参与</MenuItem>
                  <MenuItem value="关联">关联</MenuItem>
                </Select>
                <Button variant="contained" onClick={() => void decide('accepted')}>接受并写回</Button>
                <Button variant="outlined" color="error" onClick={() => void decide('rejected')}>拒绝</Button>
              </Box>
            </>
          ) : (
            <Typography variant="body2" color="text.secondary">从左侧选择一条复核项查看原文证据；也可使用上方批量操作</Typography>
          )}
        </Paper>
      </Box>
    </Box>
  )
}
