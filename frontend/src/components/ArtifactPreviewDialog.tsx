import { useEffect, useState, type ReactElement } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  Alert, Box, Button, CircularProgress, Dialog, DialogActions, DialogContent,
  DialogTitle, Table, TableBody, TableCell, TableContainer, TableHead, TableRow,
  Typography,
} from '@mui/material'
import api from '../api/client'

export interface ArtifactPreviewTarget {
  id: number
  title: string
  file_name: string
  browse_url: string
  preview_url: string
  capability: string
}

interface PreviewData {
  capability: 'text' | 'html' | 'table'
  content?: string
  headers?: string[]
  rows?: string[][]
  truncated?: boolean
  file_name?: string
}

interface Props {
  artifact: ArtifactPreviewTarget | null
  onClose: () => void
}

export default function ArtifactPreviewDialog({ artifact, onClose }: Props): ReactElement {
  const [data, setData] = useState<PreviewData | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    setData(null)
    setError('')
    if (!artifact?.preview_url) return
    setLoading(true)
    api.get(artifact.preview_url)
      .then((response) => setData(response.data.data as PreviewData))
      .catch(() => setError('相关内容读取失败，请下载原文件查看'))
      .finally(() => setLoading(false))
  }, [artifact])

  return (
    <Dialog
      open={Boolean(artifact)}
      onClose={onClose}
      maxWidth="lg"
      fullWidth
      PaperProps={{ sx: { height: '86vh' } }}
    >
      <DialogTitle sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
        <Typography variant="subtitle1" sx={{ flexGrow: 1 }}>
          内容预览 · {artifact?.file_name || artifact?.title || ''}
        </Typography>
        {data?.capability === 'html' && (
          <Typography variant="caption" color="text.secondary">沙箱浏览 · JS 仅在客户端执行</Typography>
        )}
        {data?.truncated && (
          <Typography variant="caption" color="text.secondary">仅展示前部内容</Typography>
        )}
      </DialogTitle>
      <DialogContent dividers sx={{ p: 0 }}>
        {loading && (
          <Box sx={{ display: 'flex', justifyContent: 'center', p: 6 }}>
            <CircularProgress size={28} />
          </Box>
        )}
        {error && <Alert severity="error" sx={{ m: 2 }}>{error}</Alert>}
        {!loading && !error && data?.capability === 'html' && (
          <iframe
            title={artifact?.file_name || 'HTML 内容预览'}
            sandbox="allow-scripts"
            srcDoc={data.content || ''}
            style={{ width: '100%', height: '100%', border: 0, background: '#ffffff' }}
          />
        )}
        {!loading && !error && data?.capability === 'text' && (
          (artifact?.file_name || '').toLowerCase().endsWith('.md') ? (
            <Box className="article-body" sx={{ p: 2.5, '& img': { maxWidth: '100%' } }}>
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{data.content || ''}</ReactMarkdown>
            </Box>
          ) : (
            <Box component="pre" sx={{
              m: 0, p: 2.5, whiteSpace: 'pre-wrap', wordBreak: 'break-word',
              fontFamily: 'monospace', fontSize: 13, lineHeight: 1.65,
            }}>
              {data.content || '（文档无文字内容）'}
            </Box>
          )
        )}
        {!loading && !error && data?.capability === 'table' && (
          <TableContainer sx={{ p: 2 }}>
            <Table size="small" stickyHeader>
              <TableHead>
                <TableRow>
                  {(data.headers || []).map((head, index) => (
                    <TableCell key={index} sx={{ fontWeight: 600, whiteSpace: 'nowrap' }}>
                      {head || `列 ${index + 1}`}
                    </TableCell>
                  ))}
                </TableRow>
              </TableHead>
              <TableBody>
                {(data.rows || []).map((row, rowIndex) => (
                  <TableRow key={rowIndex}>
                    {(data.headers || row).map((_, colIndex) => (
                      <TableCell key={colIndex} sx={{ maxWidth: 320, overflowWrap: 'anywhere' }}>
                        {row[colIndex] ?? ''}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            {!data.rows?.length && (
              <Typography variant="body2" color="text.secondary" sx={{ p: 2 }}>
                表格无数据行。
              </Typography>
            )}
          </TableContainer>
        )}
      </DialogContent>
      <DialogActions>
        <Button href={artifact?.browse_url || ''} target="_blank" rel="noopener noreferrer">
          下载原文件
        </Button>
        <Button onClick={onClose}>关闭</Button>
      </DialogActions>
    </Dialog>
  )
}
