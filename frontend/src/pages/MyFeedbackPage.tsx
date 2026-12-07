import { useCallback, useEffect, useState, type ReactElement } from 'react'
import {
  Alert, Box, Button, Chip, Drawer, FormControl, InputLabel, MenuItem, Paper,
  Select, Table, TableBody, TableCell, TableHead, TablePagination, TableRow,
  Typography,
} from '@mui/material'
import api from '../api/client'
import GuideNote from '../components/GuideNote'
import AttachmentPreview, { type FeedbackAttachment } from '../components/AttachmentPreview'
import { describeApiError } from '../utils/apiError'

interface FeedbackItem {
  submission_id: string
  created_at: string
  target_type: string
  target_id: string
  target_title: string
  category: string
  summary: string
  status: string
}

interface FeedbackDetail extends FeedbackItem {
  detail: string
  proposed_value: string
  evidence_quote: string
  handler_note: string
  handled_by: string
  handled_at: string
  withdrawn_at: string
  attachments: {
    attachment_id: string; kind: string; original_name: string; url: string
  }[]
}

const STATUS_LABEL: Record<string, string> = {
  submitted: '已提交', reviewing: '处理中', accepted: '已采纳',
  rejected: '未采纳', needs_info: '需补充', withdrawn: '已撤回',
}
const TYPE_LABEL: Record<string, string> = {
  article: '档案', event: '事件', report: '报告', person: '人物',
  correction: '修正', supplement: '补充', source: '来源',
}

export default function MyFeedbackPage(): ReactElement {
  const [items, setItems] = useState<FeedbackItem[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(0)
  const [size, setSize] = useState(50)
  const [status, setStatus] = useState('')
  const [category, setCategory] = useState('')
  const [detail, setDetail] = useState<FeedbackDetail | null>(null)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [preview, setPreview] = useState<FeedbackAttachment | null>(null)

  const load = useCallback(async () => {
    try {
      const response = await api.get('/api/v1/feedback/mine', {
        params: { status, category, page: page + 1, size },
      })
      setItems(response.data.data.items)
      setTotal(response.data.data.total)
    } catch (err: unknown) {
      setError(describeApiError(err, '反馈列表加载失败'))
    }
  }, [status, category, page, size])
  useEffect(() => { void load() }, [load])

  const openDetail = async (id: string) => {
    try {
      const response = await api.get(`/api/v1/feedback/mine/${id}`)
      setDetail(response.data.data)
    } catch (err: unknown) {
      setError(describeApiError(err, '反馈详情加载失败'))
    }
  }

  const withdraw = async () => {
    if (!detail) return
    try {
      await api.post(`/api/v1/feedback/mine/${detail.submission_id}/withdraw`)
      setMessage('已撤回；记录仍保留供管理员追溯')
      setDetail(null)
      await load()
    } catch (err: unknown) {
      setError(describeApiError(err, '撤回失败'))
    }
  }

  const canWithdraw = detail && ['submitted', 'reviewing', 'needs_info'].includes(detail.status)

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Typography variant="h1">我的反馈</Typography>
      <GuideNote title="说明" items={[
        '这里只显示你提交的史料校正与补充意见；提交后不能物理删除。',
        '撤回仅改变状态为「已撤回」，管理员仍可查看完整历史。',
        '附件仅提交人与管理员可下载。',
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
            <InputLabel>类型</InputLabel>
            <Select value={category} label="类型" onChange={(e) => { setCategory(e.target.value); setPage(0) }}>
              <MenuItem value="">全部</MenuItem>
              <MenuItem value="correction">修正</MenuItem>
              <MenuItem value="supplement">补充</MenuItem>
              <MenuItem value="source">来源</MenuItem>
            </Select>
          </FormControl>
        </Box>
        <Table size="small" sx={{ minWidth: 780 }}>
          <TableHead><TableRow>
            <TableCell>提交时间</TableCell><TableCell>目标</TableCell><TableCell>类型</TableCell>
            <TableCell>摘要</TableCell><TableCell>状态</TableCell><TableCell>操作</TableCell>
          </TableRow></TableHead>
          <TableBody>
            {items.map((item) => (
              <TableRow key={item.submission_id}>
                <TableCell>{item.created_at}</TableCell>
                <TableCell>{TYPE_LABEL[item.target_type] || item.target_type} · {item.target_title || item.target_id}</TableCell>
                <TableCell>{TYPE_LABEL[item.category] || item.category}</TableCell>
                <TableCell>{item.summary}</TableCell>
                <TableCell><Chip size="small" label={STATUS_LABEL[item.status] || item.status} /></TableCell>
                <TableCell><Button size="small" onClick={() => void openDetail(item.submission_id)}>查看</Button></TableCell>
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
          <Box sx={{ width: 440, p: 3, display: 'grid', gap: 1.5 }}>
            <Typography variant="h5">反馈详情</Typography>
            <Typography variant="caption" color="text.secondary">{detail.submission_id}</Typography>
            <Typography variant="body2">{detail.target_title || detail.target_id}</Typography>
            <Chip size="small" label={STATUS_LABEL[detail.status] || detail.status} sx={{ justifySelf: 'start' }} />
            <Typography variant="subtitle2">摘要</Typography><Typography variant="body2">{detail.summary}</Typography>
            <Typography variant="subtitle2">详细说明</Typography><Typography variant="body2">{detail.detail || '—'}</Typography>
            <Typography variant="subtitle2">建议修改值</Typography><Typography variant="body2">{detail.proposed_value || '—'}</Typography>
            <Typography variant="subtitle2">原文证据</Typography><Typography variant="body2">{detail.evidence_quote || '—'}</Typography>
            <Typography variant="subtitle2">处理备注</Typography><Typography variant="body2">{detail.handler_note || '—'}</Typography>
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
            {canWithdraw && <Button color="warning" onClick={() => void withdraw()}>撤回（保留记录）</Button>}
          </Box>
        )}
      </Drawer>
      <AttachmentPreview attachment={preview} onClose={() => setPreview(null)} />
    </Box>
  )
}
