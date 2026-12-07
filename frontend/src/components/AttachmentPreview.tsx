import { useEffect, useState, type ReactElement } from 'react'
import {
  Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle,
  Typography,
} from '@mui/material'
import ZoomIn from '@mui/icons-material/ZoomIn'
import ZoomOut from '@mui/icons-material/ZoomOut'
import RestartAlt from '@mui/icons-material/RestartAlt'
import api from '../api/client'

export interface FeedbackAttachment {
  attachment_id: string
  kind: string
  original_name: string
  content_type?: string
  url?: string
}

interface Props {
  attachment: FeedbackAttachment | null
  onClose: () => void
}

function kindOf(name: string, contentType = ''): string {
  const ext = name.toLowerCase().split('.').pop() || ''
  if (['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp'].includes(ext)) return 'image'
  if (ext === 'pdf' || contentType.includes('pdf')) return 'pdf'
  if (['txt', 'md'].includes(ext)) return 'text'
  return 'document'
}

export default function AttachmentPreview({ attachment, onClose }: Props): ReactElement {
  const [scale, setScale] = useState(1)
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const kind = attachment ? kindOf(attachment.original_name, attachment.content_type) : 'document'
  const source = attachment
    ? `/api/v1/feedback/attachments/${attachment.attachment_id}`
    : ''

  useEffect(() => {
    setScale(1); setText(''); setError('')
    if (!attachment || kind !== 'text') return
    setLoading(true)
    api.get(source, { responseType: 'text' })
      .then((response) => setText(String(response.data || '')))
      .catch(() => setError('附件内容读取失败'))
      .finally(() => setLoading(false))
  }, [attachment, kind, source])

  const zoom = (delta: number) => {
    setScale((prev) => Math.min(4, Math.max(0.25, Number((prev + delta).toFixed(2)))))
  }

  return (
    <Dialog open={Boolean(attachment)} onClose={onClose} maxWidth="lg" fullWidth
      PaperProps={{ sx: { height: '88vh', bgcolor: 'background.paper' } }}>
      <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
        <Typography variant="subtitle1" sx={{ flexGrow: 1 }}>
          附件预览 · {attachment?.original_name || ''}
        </Typography>
        {kind === 'image' && (
          <>
            <Button size="small" startIcon={<ZoomOut />} onClick={() => zoom(-0.25)}>缩小</Button>
            <Typography variant="caption" sx={{ minWidth: 48, textAlign: 'center' }}>{Math.round(scale * 100)}%</Typography>
            <Button size="small" startIcon={<ZoomIn />} onClick={() => zoom(0.25)}>放大</Button>
            <Button size="small" startIcon={<RestartAlt />} onClick={() => setScale(1)}>复位</Button>
          </>
        )}
      </DialogTitle>
      <DialogContent dividers sx={{ p: 0, overflow: 'auto', bgcolor: 'background.default' }}>
        {!attachment && null}
        {attachment && kind === 'image' && (
          <Box
            sx={{
              minHeight: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center',
              p: 2, cursor: 'zoom-in',
            }}
            onClick={() => zoom(0.25)}
            onWheel={(event) => zoom(event.deltaY < 0 ? 0.1 : -0.1)}
          >
            <Box component="img" src={source} alt={attachment.original_name}
              style={{ maxWidth: 'none', transform: `scale(${scale})`, transformOrigin: 'center', transition: 'transform .15s' }} />
          </Box>
        )}
        {attachment && kind === 'pdf' && (
          <Box component="iframe" src={source} title={attachment.original_name}
            style={{ width: '100%', height: '100%', border: 0 }} />
        )}
        {attachment && kind === 'text' && (
          <Box sx={{ p: 2 }}>
            {loading && <Typography variant="body2">加载中…</Typography>}
            {error && <Alert severity="error">{error}</Alert>}
            {!loading && !error && (
              <Box component="pre" sx={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', fontFamily: 'monospace', fontSize: 13 }}>
                {text}
              </Box>
            )}
          </Box>
        )}
        {attachment && kind === 'document' && (
          <Box sx={{ p: 4, display: 'grid', gap: 1.5, justifyItems: 'center' }}>
            <Alert severity="info" sx={{ width: '100%' }}>
              浏览器不能直接在线排版 DOC/DOCX；可下载后用本地文档软件打开。
            </Alert>
            <Typography variant="body2">{attachment.original_name}</Typography>
          </Box>
        )}
      </DialogContent>
      <DialogActions>
        <Button href={source} target="_blank" rel="noopener noreferrer">下载 / 新窗口打开</Button>
        <Button onClick={onClose}>关闭</Button>
      </DialogActions>
    </Dialog>
  )
}
