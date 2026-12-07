import { useState, type ChangeEvent, type ReactElement } from 'react'
import {
  Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent,
  DialogTitle, FormControl, InputLabel, MenuItem, Select, TextField, Typography,
} from '@mui/material'
import api from '../api/client'
import { describeApiError } from '../utils/apiError'

interface Props {
  open: boolean
  onClose: () => void
  targetType: 'article' | 'event' | 'report' | 'person'
  targetId: string
  targetTheme?: string
  targetTitle?: string
  targetUrl?: string
}

const CATEGORY_LABEL: Record<string, string> = {
  correction: '修正性意见', supplement: '补充材料', source: '来源补充',
}

export default function FeedbackDialog(props: Props): ReactElement {
  const [category, setCategory] = useState('correction')
  const [summary, setSummary] = useState('')
  const [detail, setDetail] = useState('')
  const [proposed, setProposed] = useState('')
  const [quote, setQuote] = useState('')
  const [urls, setUrls] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [done, setDone] = useState('')

  const submit = async () => {
    setBusy(true); setError(''); setDone('')
    try {
      const body = new FormData()
      body.append('target_type', props.targetType)
      body.append('target_id', props.targetId)
      body.append('target_theme', props.targetTheme || '')
      body.append('target_title', props.targetTitle || '')
      body.append('target_url', props.targetUrl || '')
      body.append('category', category)
      body.append('summary', summary)
      body.append('detail', detail)
      body.append('proposed_value', proposed)
      body.append('evidence_quote', quote)
      urls.split('\n').map((line) => line.trim()).filter(Boolean)
        .forEach((url) => body.append('urls', url))
      files.forEach((file) => body.append('files', file))
      const response = await api.post('/api/v1/feedback/submissions', body, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      setDone(`提交成功：${response.data.data.submission_id}`)
      setSummary(''); setDetail(''); setProposed(''); setQuote(''); setUrls(''); setFiles([])
    } catch (err: unknown) {
      setError(describeApiError(err, '反馈提交失败'))
    } finally {
      setBusy(false)
    }
  }

  const onFiles = (event: ChangeEvent<HTMLInputElement>) => {
    setFiles(Array.from(event.target.files || []).slice(0, 10))
  }

  return (
    <Dialog open={props.open} onClose={props.onClose} maxWidth="sm" fullWidth>
      <DialogTitle>提交校正 / 补充材料</DialogTitle>
      <DialogContent sx={{ display: 'grid', gap: 1.5, mt: 1 }}>
        <Typography variant="caption" color="text.secondary">
          目标：{props.targetTitle || `${props.targetType} ${props.targetId}`}
        </Typography>
        <FormControl size="small" fullWidth>
          <InputLabel>类型</InputLabel>
          <Select value={category} label="类型" onChange={(e) => setCategory(e.target.value)}>
            {Object.entries(CATEGORY_LABEL).map(([key, label]) => (
              <MenuItem key={key} value={key}>{label}</MenuItem>
            ))}
          </Select>
        </FormControl>
        <TextField label="一句话摘要" required value={summary} onChange={(e) => setSummary(e.target.value)} size="small" />
        <TextField label="详细说明" multiline minRows={3} value={detail} onChange={(e) => setDetail(e.target.value)} size="small" />
        <TextField label="建议修改值（可选）" value={proposed} onChange={(e) => setProposed(e.target.value)} size="small" />
        <TextField label="原文证据（可选）" multiline minRows={2} value={quote} onChange={(e) => setQuote(e.target.value)} size="small" />
        <TextField label="补充网址（每行一个，可选）" multiline minRows={2} value={urls} onChange={(e) => setUrls(e.target.value)} size="small" />
        <Box>
          <Button component="label" size="small" variant="outlined">
            选择附件（最多 10 个，单个 ≤20MB）
            <input hidden type="file" multiple onChange={onFiles} />
          </Button>
          <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap', mt: 1 }}>
            {files.map((file, index) => (
              <Chip key={`${file.name}-${index}`} size="small" label={file.name} />
            ))}
          </Box>
        </Box>
        {error && <Alert severity="error">{error}</Alert>}
        {done && <Alert severity="success">{done}</Alert>}
      </DialogContent>
      <DialogActions>
        <Button onClick={props.onClose}>关闭</Button>
        <Button variant="contained" disabled={busy || !summary.trim()} onClick={() => void submit()}>提交</Button>
      </DialogActions>
    </Dialog>
  )
}
