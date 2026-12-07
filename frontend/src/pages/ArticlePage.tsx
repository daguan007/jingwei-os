import { useEffect, useState, type ReactElement } from 'react'
import { Alert, Box, Button, Chip, Link, Paper, Typography } from '@mui/material'
import { ArrowBack } from '@mui/icons-material'
import { useNavigate, useParams } from 'react-router-dom'
import DOMPurify from 'dompurify'
import api from '../api/client'
import GuideNote from '../components/GuideNote'
import FeedbackEntry from '../components/FeedbackEntry'
import FilePreviewDialog from '../components/FilePreviewDialog'

interface Attachment {
  url: string
  local_url: string | null
  preview_url: string | null
  name: string
}
interface Article {
  id: number
  title: string
  publisher: string
  publish_time: string
  source_url: string
  body_html: string
  attachments: Attachment[]
  theme: string
  theme_name: string
  error: string | null
}

export default function ArticlePage({ modal = false }: { modal?: boolean }): ReactElement {
  const { theme, id } = useParams()
  const navigate = useNavigate()
  const [article, setArticle] = useState<Article | null>(null)
  const [error, setError] = useState('')
  const [preview, setPreview] = useState<{ url: string; name: string } | null>(null)

  useEffect(() => {
    api.get(`/api/article/${theme}/${id}`)
      .then((response) => setArticle(response.data.article))
      .catch((err: unknown) => {
        const status = (err as { response?: { status?: number } })?.response?.status
        setError(status === 403 ? '该材料当前不可见，请联系管理员' : '文档详情加载失败')
      })
  }, [theme, id])

  const sanitized = DOMPurify.sanitize(article?.body_html || '') as string
  // 外链统一补 rel，避免 reverse tabnabbing
  const safeBody = sanitized.replace(
    /<a(?=[^>]*target=["']_blank["'])(?![^>]*\brel=)/gi,
    '<a rel="noopener noreferrer"',
  )
  const safeExternal = (url: string): string => {
    try {
      const parsed = new URL(url, location.origin)
      return ['http:', 'https:'].includes(parsed.protocol) ? parsed.href : ''
    } catch {
      return ''
    }
  }
  const sourceLink = safeExternal(article?.source_url || '')
  // 本地史料使用伪 URL（含中文文件名），new URL() 会转成 200+ 字符的百分号编码，
  // 显示时解码回原文并限制宽度换行，避免撑破详情卡片；伪地址不做外链跳转。
  const sourceLabel = (() => {
    try { return decodeURIComponent(sourceLink) } catch { return sourceLink }
  })()
  const isLocalArchive = (() => {
    try { return new URL(sourceLink).hostname === 'archive.local' } catch { return false }
  })()

  return (
    <Box sx={{
      display: 'grid', gap: 2, width: '100%',
      // 模态框内保持文档式居中版式，避免正文被全屏横向拉伸
      maxWidth: modal ? 960 : undefined,
      mx: modal ? 'auto' : undefined,
    }}>
      {!modal && (
        <Button startIcon={<ArrowBack />} onClick={() => navigate('/search')} sx={{ justifySelf: 'start' }} size="small">
          返回检索
        </Button>
      )}
      {article && (
        <FeedbackEntry
          targetType="article" targetId={String(id || '')}
          targetTheme={String(theme || '')} targetTitle={article.title}
          targetUrl={typeof window !== 'undefined' ? `${window.location.pathname}${window.location.search}` : ''}
        />
      )}
      {error && <Alert severity="error">{error}</Alert>}
      {article && (
        <>
          <GuideNote dense title="这篇文档来自哪里" items={[
            '正文与附件来自五个只读归档库中的原始文档，系统不修改归档库内容。',
            '旧主机与死链图片已在展示时替换为占位符；本地附件通过短时效签名链接访问。',
            '文档中提到的事件、人物与研究报告由规则抽取或人工研究生成，可在左侧导航交叉查看。',
          ]} />
          <Paper sx={{ p: 3 }}>
            <Typography variant="h1" gutterBottom>{article.title}</Typography>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, mb: 2 }}>
              <Chip size="small" label={article.theme_name} />
              <Chip size="small" variant="outlined" label={`发布：${article.publish_time || '—'}`} />
              <Chip size="small" variant="outlined" label={`发布者：${article.publisher || '—'}`} />
              {article.error && <Chip size="small" color="warning" label="采集异常" />}
            </Box>
            {sourceLink && (
              <Typography
                variant="caption"
                color="text.secondary"
                sx={{ display: 'block', overflowWrap: 'anywhere', wordBreak: 'break-all' }}
              >
                原始页面：
                {isLocalArchive ? (
                  <Box component="span">{sourceLabel}（本地史料，无外部网址）</Box>
                ) : (
                  <Link href={sourceLink} target="_blank" rel="noopener noreferrer">{sourceLabel}</Link>
                )}
              </Typography>
            )}
          </Paper>

          <Paper sx={{ p: 3 }}>
            <Typography variant="h5" gutterBottom>正文</Typography>
            <Box
              className="article-body"
              sx={{ maxWidth: 760, mx: 'auto' }}
              dangerouslySetInnerHTML={{ __html: safeBody }}
            />
          </Paper>

          <Paper sx={{ p: 3 }}>
            <Typography variant="h5" gutterBottom>附件（{article.attachments.length}）</Typography>
            {article.attachments.length === 0 ? (
              <Typography variant="body2" color="text.secondary">无附件</Typography>
            ) : (
              <Box component="ul" sx={{ m: 0, pl: 2 }}>
                {article.attachments.map((item, index) => (
                  <li key={`${item.url}-${index}`} style={{ marginBottom: 6 }}>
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
                      <Typography component="span" variant="body2" color="text.secondary">
                        {item.name}（本地副本不可用）
                      </Typography>
                    )}
                  </li>
                ))}
              </Box>
            )}
          </Paper>
        </>
      )}
      <FilePreviewDialog
        open={Boolean(preview)} url={preview?.url || ''} name={preview?.name || ''}
        onClose={() => setPreview(null)}
      />
    </Box>
  )
}
