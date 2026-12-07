import { useEffect, useState, type ReactElement } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Divider, Drawer, Link, Paper,
  Typography,
} from '@mui/material'
import { Close } from '@mui/icons-material'
import DOMPurify from 'dompurify'
import api from '../api/client'
import FilePreviewDialog from './FilePreviewDialog'

interface Article {
  id: number
  title: string
  publisher: string
  publish_time: string
  source_url: string
  body_html: string
  theme?: string
  theme_name?: string
  attachments: { url: string; local_url: string | null; preview_url: string | null; name: string }[]
}

interface Props {
  open: boolean
  theme: string
  articleId: number | null
  eyebrow?: string
  onClose: () => void
}

/** 右侧抽屉：查看事件所引用的归档原文，不离开当前页。 */
export default function DocumentDrawer({
  open, theme, articleId, eyebrow, onClose,
}: Props): ReactElement {
  const [article, setArticle] = useState<Article | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [preview, setPreview] = useState<{ url: string; name: string } | null>(null)

  useEffect(() => {
    if (!open || !articleId) return
    setLoading(true)
    setError('')
    setArticle(null)
    api.get(`/api/article/${theme}/${articleId}`)
      .then((response) => setArticle(response.data.article))
      .catch(() => setError('原文加载失败'))
      .finally(() => setLoading(false))
  }, [open, theme, articleId])

  const safeBody = DOMPurify.sanitize(article?.body_html || '') as string
  const withRel = safeBody.replace(
    /<a(?=[^>]*target=["']_blank["'])(?![^>]*\brel=)/gi,
    '<a rel="noopener noreferrer"',
  )

  return (
    <Drawer
      anchor="right"
      open={open}
      onClose={onClose}
      ModalProps={{
        disableEnforceFocus: true,
        disableRestoreFocus: true,
        sx: { zIndex: 1400 },
      }}
      BackdropProps={{ sx: { bgcolor: 'rgba(0,0,0,.35)' } }}
      PaperProps={{
        role: 'dialog',
        sx: {
          width: { xs: '100%', md: 'min(920px, 72vw)' }, p: 2.5,
          zIndex: 1401,
        },
      }}
    >
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5 }}>
        <Typography variant="caption" color="text.secondary" sx={{ flexGrow: 1 }}>
          {eyebrow || '来源文档'} · {theme} #{articleId}
        </Typography>
        <Button size="small" onClick={onClose} startIcon={<Close />}>关闭</Button>
      </Box>
      <Divider sx={{ mb: 2 }} />

      {loading && <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}><CircularProgress size={26} /></Box>}
      {error && <Alert severity="error">{error}</Alert>}
      {article && (
        <Box sx={{ display: 'grid', gap: 2 }}>
          <Paper sx={{ p: 2 }}>
            <Typography variant="h5" gutterBottom>{article.title}</Typography>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
              {article.theme_name && <Chip size="small" label={article.theme_name} />}
              <Chip size="small" variant="outlined" label={`发布：${article.publish_time || '—'}`} />
              <Chip size="small" variant="outlined" label={`发布者：${article.publisher || '—'}`} />
            </Box>
            {article.source_url && (
              <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1, overflowWrap: 'anywhere', wordBreak: 'break-all' }}>
                原始页面：
                {(() => {
                  let isLocal = false
                  let label = article.source_url
                  try {
                    const parsed = new URL(article.source_url)
                    isLocal = parsed.hostname === 'archive.local'
                    label = decodeURIComponent(parsed.href)
                  } catch { /* 保留原始字符串 */ }
                  return isLocal
                    ? <>{label}（本地史料，无外部网址）</>
                    : <Link href={article.source_url} target="_blank" rel="noopener noreferrer">{label}</Link>
                })()}
              </Typography>
            )}
          </Paper>

          <Paper sx={{ p: 2 }}>
            <Typography variant="h5" gutterBottom>正文</Typography>
            <div className="article-body" dangerouslySetInnerHTML={{ __html: withRel }} />
          </Paper>

          <Paper sx={{ p: 2 }}>
            <Typography variant="h5" gutterBottom>附件（{article.attachments.length}）</Typography>
            {article.attachments.map((item, index) => (
              <Typography key={`${item.url}-${index}`} variant="body2" sx={{ py: 0.4 }}>
                {item.local_url ? (
                  <>
                    <Link href={item.local_url} target="_blank" rel="noopener noreferrer">{item.name}</Link>
                    {item.preview_url && (
                      <Button size="small" sx={{ ml: 1 }} onClick={() => setPreview({ url: item.preview_url!, name: item.name })}>
                        在线预览
                      </Button>
                    )}
                  </>
                ) : (
                  `${item.name}（本地副本不可用）`
                )}
              </Typography>
            ))}
            {!article.attachments.length && <Typography variant="body2" color="text.secondary">无附件</Typography>}
          </Paper>
        </Box>
      )}
      <FilePreviewDialog
        open={Boolean(preview)} url={preview?.url || ''} name={preview?.name || ''}
        onClose={() => setPreview(null)}
      />
    </Drawer>
  )
}
