import { useCallback, useEffect, useState, type ReactElement } from 'react'
import {
  Alert, Box, Button, Chip, Drawer, FormControl, InputLabel, MenuItem, Paper,
  Select, Table, TableBody, TableCell, TableHead, TablePagination, TableRow,
  TextField, Typography,
} from '@mui/material'
import api from '../api/client'
import GuideNote from '../components/GuideNote'
import AttachmentPreview, { type FeedbackAttachment } from '../components/AttachmentPreview'
import { describeApiError } from '../utils/apiError'

interface FeedbackItem {
  submission_id: string
  username: string
  created_at: string
  target_type: string
  target_id: string
  target_title: string
  category: string
  summary: string
  status: string
  handled_by: string
}

interface FeedbackDetail extends FeedbackItem {
  target_id: string
  target_theme: string
  target_url: string
  detail: string
  proposed_value: string
  evidence_quote: string
  handler_note: string
  review_item_id: string
  attachments: {
    attachment_id: string; kind: string; original_name: string; url: string
  }[]
}

const STATUS_LABEL: Record<string, string> = {
  submitted: '待处理', reviewing: '处理中', accepted: '已采纳',
  rejected: '未采纳', needs_info: '需补充', withdrawn: '已撤回',
}

export default function AdminFeedbackPage(): ReactElement {
  const [items, setItems] = useState<FeedbackItem[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(0)
  const [size, setSize] = useState(50)
  const [status, setStatus] = useState('')
  const [targetType, setTargetType] = useState('')
  const [category, setCategory] = useState('')
  const [detail, setDetail] = useState<FeedbackDetail | null>(null)
  const [newStatus, setNewStatus] = useState('reviewing')
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [preview, setPreview] = useState<FeedbackAttachment | null>(null)

  const load = useCallback(async () => {
    try {
      const response = await api.get('/api/v1/admin/feedback', {
        params: { status, target_type: targetType, category, page: page + 1, size },
      })
      setItems(response.data.data.items)
      setTotal(response.data.data.total)
    } catch (err: unknown) {
      setError(describeApiError(err, '反馈列表加载失败'))
    }
  }, [status, targetType, category, page, size])
  useEffect(() => { void load() }, [load])

  const openDetail = async (id: string) => {
    try {
      const response = await api.get(`/api/v1/admin/feedback/${id}`)
      setDetail(response.data.data)
      setNewStatus(response.data.data.status === 'submitted' ? 'reviewing' : response.data.data.status)
      setNote(response.data.data.handler_note || '')
    } catch (err: unknown) {
      setError(describeApiError(err, '反馈详情加载失败'))
    }
  }

  const save = async () => {
    if (!detail) return
    try {
      await api.patch(`/api/v1/admin/feedback/${detail.submission_id}`, {
        status: newStatus, note,
      })
      setMessage('处理状态已保存')
      setDetail(null)
      await load()
    } catch (err: unknown) {
      setError(describeApiError(err, '保存失败'))
    }
  }

  const toReview = async () => {
    if (!detail) return
    try {
      const response = await api.post(`/api/v1/admin/feedback/${detail.submission_id}/to-review`)
      setMessage(`已转为复核项：${response.data.data.review_item_id}`)
      await openDetail(detail.submission_id)
    } catch (err: unknown) {
      setError(describeApiError(err, '转复核失败'))
    }
  }

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Typography variant="h1">反馈管理</Typography>
      <GuideNote title="处理原则" items={[
        '用户反馈是校正/补充提议，不会自动回写原始材料、事件或报告。',
        '所有反馈只增不删；撤回也保留记录供审计追溯。',
        '可把需要人工裁决的意见转为复核项，关联到现有复核队列。',
      ]} />
      {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
      {message && <Alert severity="success" onClose={() => setMessage('')}>{message}</Alert>}
      <Paper sx={{ p: 2, display: 'grid', gap: 1.5 }}>
        <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap' }}>
          <FormControl size="small" sx={{ minWidth: 150 }}>
            <InputLabel>状态</InputLabel>
            <Select value={status} label="状态" onChange={(e) => { setStatus(e.target.value); setPage(0) }}>
              <MenuItem value="">全部</MenuItem>
              {Object.entries(STATUS_LABEL).map(([key, label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}
            </Select>
          </FormControl>
          <FormControl size="small" sx={{ minWidth: 150 }}>
            <InputLabel>目标类型</InputLabel>
            <Select value={targetType} label="目标类型" onChange={(e) => { setTargetType(e.target.value); setPage(0) }}>
              <MenuItem value="">全部</MenuItem>
              <MenuItem value="article">档案</MenuItem><MenuItem value="event">事件</MenuItem>
              <MenuItem value="report">报告</MenuItem><MenuItem value="person">人物</MenuItem>
            </Select>
          </FormControl>
          <FormControl size="small" sx={{ minWidth: 150 }}>
            <InputLabel>类别</InputLabel>
            <Select value={category} label="类别" onChange={(e) => { setCategory(e.target.value); setPage(0) }}>
              <MenuItem value="">全部</MenuItem>
              <MenuItem value="correction">修正</MenuItem><MenuItem value="supplement">补充</MenuItem>
              <MenuItem value="source">来源</MenuItem>
            </Select>
          </FormControl>
          <Button size="small" href="/api/v1/admin/feedback/export">导出 CSV</Button>
        </Box>
        <Table size="small" sx={{ minWidth: 900 }}>
          <TableHead><TableRow>
            <TableCell>提交时间</TableCell><TableCell>提交人</TableCell><TableCell>目标</TableCell>
            <TableCell>类别</TableCell><TableCell>摘要</TableCell><TableCell>状态</TableCell><TableCell>操作</TableCell>
          </TableRow></TableHead>
          <TableBody>
            {items.map((item) => (
              <TableRow key={item.submission_id}>
                <TableCell>{item.created_at}</TableCell><TableCell>{item.username}</TableCell>
                <TableCell>{item.target_type} · {item.target_title || item.target_id}</TableCell>
                <TableCell>{item.category}</TableCell><TableCell>{item.summary}</TableCell>
                <TableCell><Chip size="small" label={STATUS_LABEL[item.status] || item.status} /></TableCell>
                <TableCell><Button size="small" onClick={() => void openDetail(item.submission_id)}>处理</Button></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <TablePagination component="div" count={total} page={page} rowsPerPage={size}
          onPageChange={(_e, next) => setPage(next)}
          onRowsPerPageChange={(e) => { setSize(Number(e.target.value)); setPage(0) }}
          rowsPerPageOptions={[20, 50, 100]} labelRowsPerPage="每页" />
      </Paper>

      <Drawer anchor="right" open={Boolean(detail)} onClose={() => setDetail(null)}>
        {detail && (
          <Box sx={{ width: 480, p: 3, display: 'grid', gap: 1.5 }}>
            <Typography variant="h5">处理反馈</Typography>
            <Typography variant="caption" color="text.secondary">{detail.submission_id} · {detail.username}</Typography>
            <Typography variant="body2">{detail.target_title || detail.target_id}</Typography>
            <Typography variant="subtitle2">摘要</Typography><Typography variant="body2">{detail.summary}</Typography>
            <Typography variant="subtitle2">详细说明</Typography><Typography variant="body2">{detail.detail || '—'}</Typography>
            <Typography variant="subtitle2">建议修改值</Typography><Typography variant="body2">{detail.proposed_value || '—'}</Typography>
            <Typography variant="subtitle2">原文证据</Typography><Typography variant="body2">{detail.evidence_quote || '—'}</Typography>
            {detail.attachments.length > 0 && (
              <Box sx={{ display: 'grid', gap: 0.5 }}>
                <Typography variant="subtitle2">附件</Typography>
                {detail.attachments.map((item) => (
                  <Box key={item.attachment_id} sx={{ display: 'flex', gap: 0.5, alignItems: 'center' }}>
                    {item.kind === 'upload' ? (
                      <Button size="small" onClick={() => setPreview(item)}>预览 {item.original_name}</Button>
                    ) : (
                      <Button size="small" href={item.url} target="_blank" rel="noopener noreferrer">{item.url}</Button>
                    )}
                  </Box>
                ))}
              </Box>
            )}
            <FormControl size="small" fullWidth>
              <InputLabel>状态</InputLabel>
              <Select value={newStatus} label="状态" onChange={(e) => setNewStatus(e.target.value)}>
                {Object.entries(STATUS_LABEL).map(([key, label]) => <MenuItem key={key} value={key}>{label}</MenuItem>)}
              </Select>
            </FormControl>
            <TextField label="处理备注" multiline minRows={3} size="small" value={note} onChange={(e) => setNote(e.target.value)} />
            <Box sx={{ display: 'flex', gap: 1 }}>
              <Button variant="contained" onClick={() => void save()}>保存处理</Button>
              <Button disabled={detail.status === 'withdrawn'} onClick={() => void toReview()}>转为复核项</Button>
            </Box>
          </Box>
        )}
      </Drawer>
      <AttachmentPreview attachment={preview} onClose={() => setPreview(null)} />
    </Box>
  )
}
