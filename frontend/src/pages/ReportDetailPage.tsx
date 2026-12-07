import { useEffect, useMemo, useRef, useState, type ReactElement } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Divider, Drawer, IconButton, Paper,
  Tab, Tabs, Tooltip, Typography,
} from '@mui/material'
import {
  ArrowBack, Close, Description, FolderOpen, Lock, OpenInNew,
} from '@mui/icons-material'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { useLocation, useNavigate, useParams } from 'react-router-dom'
import api from '../api/client'
import GuideNote from '../components/GuideNote'
import FeedbackEntry from '../components/FeedbackEntry'
import ArtifactPreviewDialog, { type ArtifactPreviewTarget } from '../components/ArtifactPreviewDialog'

interface Citation {
  ref_key: string
  title: string
  source_url: string
  archive_theme: string | null
  archive_id: number | null
  archive_title?: string | null
  quote?: string
  location?: string
  source_type?: string
  artifact_id?: number | null
  material_visible?: boolean
  material_visibility?: string
}

interface Artifact {
  id: number
  kind: string
  title: string
  description: string
  version_id: number | null
  visibility: string
  sort_order: number
  has_file: boolean
  file_name: string
  capability: 'text' | 'html' | 'table' | 'pdf' | 'image' | 'download'
  force_download: boolean
  browse_url: string
  preview_url: string
  external_url: string
}

interface Version {
  id: number
  version_label: string
  status: string
  changelog: string
  published_at: string
  source_count: number
}

interface ReportDetail {
  slug: string
  title: string
  summary: string
  category: string
  category_slug?: string
  category_name?: string
  content: string
  citations: Record<string, Citation[]>
  citation_count: number
  resolved_count: number
  updated_at: string
  versions: Version[]
  artifacts: Artifact[]
  current_version: Version | null
}

const STATUS_LABEL: Record<string, string> = {
  official: '正式版',
  review: '评审中',
  draft: '草稿',
  archived: '历史版',
}

const KIND_LABEL: Record<string, string> = {
  csv: '索引表',
  json: '统计数据',
  source: '权威来源',
  scan: '史料扫描',
  html: '阅读版',
  doc: '文档',
  image: '图片',
  other: '其他',
}

export default function ReportDetailPage(): ReactElement {
  const { slug } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const [report, setReport] = useState<ReportDetail | null>(null)
  const [error, setError] = useState('')
  const [versionId, setVersionId] = useState<number | ''>('')
  const [activeRef, setActiveRef] = useState('')
  const [drawerRef, setDrawerRef] = useState('')
  const [sideTab, setSideTab] = useState(0)
  const [loading, setLoading] = useState(false)
  const [previewArtifact, setPreviewArtifact] = useState<ArtifactPreviewTarget | null>(null)
  const scrollTimer = useRef<number | undefined>(undefined)

  useEffect(() => {
    const query = versionId === '' ? '' : `?version_id=${versionId}`
    setLoading(true)
    // P1-6：请求开始即清空错误，避免一次失败后永久卡在错误页
    setError('')
    api.get(`/api/v1/reports/${slug}${query}`)
      .then((response) => {
        setReport(response.data.data)
        setActiveRef('')
        setDrawerRef('')
      })
      .catch(() => setError('研究报告加载失败（可能不存在或当前不可见）'))
      .finally(() => setLoading(false))
    return () => {
      if (scrollTimer.current) window.clearTimeout(scrollTimer.current)
    }
  }, [slug, versionId])

  // 把 [A1] 角标转换为可点击锚点；点击后打开右侧引述浮窗
  const content = useMemo(
    () => (report?.content || '').replace(
      /\[([A-Za-z]+\d+)\]/g, '[$1](#cite-$1)',
    ),
    [report],
  )

  const openArchive = (theme: string, id: number) => {
    navigate(`/article/${theme}/${id}`, { state: { background: location } })
  }

  // P1-8：外链协议白名单，避免 javascript: 等危险协议进入 href
  const safeExternal = (url: string): string => {
    try {
      const parsed = new URL(url, window.location.origin)
      return ['http:', 'https:'].includes(parsed.protocol) ? parsed.href : ''
    } catch {
      return ''
    }
  }

  const showCitation = (key: string) => {
    setActiveRef(key)
    setDrawerRef(key)
  }

  const revealArtifact = (artifactId?: number | null) => {
    setDrawerRef('')
    if (!artifactId) return
    setSideTab(1)
    // 相关件列表滚动到对应项；清理旧 timer，避免过期 DOM 操作
    if (scrollTimer.current) window.clearTimeout(scrollTimer.current)
    scrollTimer.current = window.setTimeout(() => {
      document.getElementById(`artifact-${artifactId}`)?.scrollIntoView({ block: 'nearest' })
    }, 80)
  }

  // 引用浮窗里的「浏览研究附件」：能结构化预览的走弹窗，其余（PDF/图片）直接
  // 走带鉴权的安全浏览端点；找不到对象时退化为定位到相关件列表。
  const openCitationArtifact = (artifactId: number) => {
    const artifact = (report?.artifacts || []).find((item) => item.id === artifactId)
    if (!artifact) { revealArtifact(artifactId); return }
    setDrawerRef('')
    if (artifact.preview_url) setPreviewArtifact(artifact)
    else if (artifact.browse_url) window.open(artifact.browse_url, '_blank', 'noopener,noreferrer')
    else revealArtifact(artifactId)
  }

  if (!report) {
    return loading
      ? <Box sx={{ display: 'flex', justifyContent: 'center', p: 6 }}><CircularProgress /></Box>
      : <Alert severity="error" action={<Button size="small" onClick={() => navigate(-1)}>返回</Button>}>{error || '研究报告加载失败'}</Alert>
  }

  const drawerItems = drawerRef ? (report.citations[drawerRef] || []) : []
  const citations = Object.entries(report.citations)
  const artifacts = report.artifacts || []

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
      {loading && <Box sx={{ display: 'flex', justifyContent: 'center', p: 2 }}><CircularProgress size={24} /></Box>}
      <Button
        startIcon={<ArrowBack />} size="small" sx={{ justifySelf: 'start' }}
        onClick={() => navigate(report.category_slug ? `/reports/category/${report.category_slug}` : '/reports')}
      >
        返回{report.category_name || '研究报告'}
      </Button>

      <FeedbackEntry
        targetType="report" targetId={String(slug || '')} targetTitle={report?.title || ''}
        targetUrl={typeof window !== 'undefined' ? `${window.location.pathname}${window.location.search}` : ''}
      />
        <Paper sx={{ p: 3 }}>
        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1 }}>
          <Chip size="small" label={report.category} />
          <Chip size="small" variant="outlined" label={`引用 ${report.citation_count} 条`} />
          <Chip size="small" variant="outlined" color="success" label={`原文回链 ${report.resolved_count} 条`} />
          {report.current_version && (
            <Chip
              size="small"
              color={report.current_version.status === 'official' ? 'primary' : 'default'}
              label={`${report.current_version.version_label} · ${STATUS_LABEL[report.current_version.status] || report.current_version.status}`}
            />
          )}
          {report.updated_at && (
            <Typography variant="caption" color="text.secondary">
              更新于 {report.updated_at.replace('T', ' ')}
            </Typography>
          )}
        </Box>
        <Typography variant="h1">{report.title}</Typography>
        {(report.versions || []).length > 0 && (
          <Box sx={{ mt: 2, display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
            <Typography variant="body2" color="text.secondary">版本</Typography>
            {report.versions.map((v) => (
              <Chip
                key={v.id}
                size="small"
                clickable
                variant={v.id === report.current_version?.id ? 'filled' : 'outlined'}
                color={v.status === 'official' ? 'primary' : 'default'}
                label={`${v.version_label}${v.status === 'official' ? ' · 正式' : ''}`}
                onClick={() => setVersionId(v.id === report.current_version?.id ? '' : v.id)}
              />
            ))}
            {report.current_version?.changelog && (
              <Tooltip title={report.current_version.changelog}>
                <Typography variant="caption" color="text.secondary" sx={{ cursor: 'help' }}>
                  （查看本版变更说明）
                </Typography>
              </Tooltip>
            )}
          </Box>
        )}
      </Paper>

      <GuideNote title="版本、引述与相关件" items={[
        '一份报告即一个研究主题；版本切换后可查看当时的正文、引用与相关件，正式版对普通用户默认呈现。',
        '点击正文中的 [A1] 角标，右侧浮窗展示该引述的摘录、出处与相关件；有归档回链的可直接打开原始文档。',
        '相关件包括索引表、统计 JSON、权威来源原文副本与史料扫描件，均归属具体版本。',
        '报告分类与单篇报告均可由管理员设置可见性，隐藏内容对普通用户返回 404。',
      ]} />

      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', lg: 'minmax(0,1fr) 360px' }, gap: 2, alignItems: 'start' }}>
        <Paper sx={{ p: 3, maxWidth: 960, width: '100%', mx: 'auto' }}>
          <Box className="article-body">
            <ReactMarkdown
              remarkPlugins={[remarkGfm]}
              components={{
                a: ({ href, children }) => {
                  if (href?.startsWith('#cite-')) {
                    const key = href.slice(6)
                    return (
                      <Box
                        component="a"
                        href={href}
                        onClick={(event) => { event.preventDefault(); showCitation(key) }}
                        sx={{
                          color: 'primary.main', cursor: 'pointer', fontSize: '0.82em',
                          borderBottom: '1px dotted currentColor', textDecoration: 'none',
                        }}
                      >
                        {children}
                      </Box>
                    )
                  }
                  return <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
                },
              }}
            >
              {content}
            </ReactMarkdown>
          </Box>
        </Paper>

        <Paper sx={{ p: 2, position: { lg: 'sticky' }, top: 80 }}>
          <Tabs value={sideTab} onChange={(_, value: number) => setSideTab(value)} variant="fullWidth" sx={{ mb: 1.5 }}>
            <Tab label={`引用来源 (${citations.length})`} />
            <Tab label={`相关件 (${artifacts.length})`} />
          </Tabs>

          {sideTab === 0 && (
            <Box sx={{ display: 'grid', gap: 1.25, maxHeight: 620, overflowY: 'auto' }}>
              {citations.map(([key, items]) => (
                <Box
                  key={key}
                  sx={{
                    p: 1.25, borderRadius: 2, border: '1px solid',
                    borderColor: activeRef === key ? 'primary.main' : 'divider',
                    bgcolor: activeRef === key ? 'action.selected' : 'transparent',
                    cursor: 'pointer',
                  }}
                  onClick={() => showCitation(key)}
                >
                  <Typography variant="body2" sx={{ fontWeight: 600 }}>[{key}]</Typography>
                  {items.map((item, index) => (
                    <Box key={`${item.source_url}-${index}`} sx={{ mt: 0.5 }}>
                      <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5 }}>
                        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', overflowWrap: 'anywhere', wordBreak: 'break-all' }}>
                          {item.title || item.archive_title || item.source_url}
                        </Typography>
                        {item.material_visible === false && (
                          <Tooltip title="原材料当前不可见，点击后将提示不可访问">
                            <Lock sx={{ fontSize: 14 }} color="warning" />
                          </Tooltip>
                        )}
                      </Box>
                      {item.quote && (
                        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.5 }}>
                          “{item.quote.slice(0, 70)}{item.quote.length > 70 ? '…' : ''}”
                        </Typography>
                      )}
                      <Button
                        size="small" startIcon={<Description />}
                        onClick={(event) => { event.stopPropagation(); showCitation(key) }}
                      >
                        查看引述
                      </Button>
                    </Box>
                  ))}
                </Box>
              ))}
              {!citations.length && (
                <Typography variant="body2" color="text.secondary">
                  本报告未标注编号引用，来源以文末说明为准。
                </Typography>
              )}
            </Box>
          )}

          {sideTab === 1 && (
            <Box sx={{ display: 'grid', gap: 1, maxHeight: 620, overflowY: 'auto' }}>
              {artifacts.map((item) => (
                <Box
                  key={item.id}
                  id={`artifact-${item.id}`}
                  sx={{ p: 1.25, borderRadius: 2, border: '1px solid', borderColor: 'divider' }}
                >
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.75 }}>
                    <FolderOpen sx={{ fontSize: 16 }} color="action" />
                    <Typography variant="body2" sx={{ fontWeight: 600 }}>{item.title}</Typography>
                  </Box>
                  <Chip size="small" variant="outlined" label={KIND_LABEL[item.kind] || item.kind} sx={{ mt: 0.75 }} />
                  {item.description && (
                    <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.5 }}>
                      {item.description}
                    </Typography>
                  )}
                  {item.file_name && (
                    <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.5, fontFamily: 'monospace' }}>
                      文档：{item.file_name}
                    </Typography>
                  )}
                  {item.external_url && safeExternal(item.external_url) && (
                    <Button
                      size="small" href={safeExternal(item.external_url)} target="_blank" rel="noopener noreferrer"
                      startIcon={<OpenInNew />} sx={{ mt: 0.5, mr: 0.5 }}
                    >
                      打开来源
                    </Button>
                  )}
                  {item.browse_url && (item.capability === 'text' || item.capability === 'html' || item.capability === 'table') && (
                    <Button
                      size="small" onClick={() => setPreviewArtifact(item)}
                      startIcon={<Description />} sx={{ mt: 0.5, mr: 0.5 }}
                    >
                      浏览内容
                    </Button>
                  )}
                  {item.browse_url && (item.capability === 'pdf' || item.capability === 'image') && (
                    <Button
                      size="small" href={item.browse_url} target="_blank" rel="noopener noreferrer"
                      startIcon={<OpenInNew />} sx={{ mt: 0.5, mr: 0.5 }}
                    >
                      浏览文件
                    </Button>
                  )}
                  {item.browse_url && item.capability === 'download' && (
                    <Button
                      size="small" href={item.browse_url} target="_blank" rel="noopener noreferrer"
                      startIcon={<FolderOpen />} sx={{ mt: 0.5 }}
                    >
                      下载
                    </Button>
                  )}
                </Box>
              ))}
              {!artifacts.length && (
                <Typography variant="body2" color="text.secondary">本版本暂无相关件。</Typography>
              )}
            </Box>
          )}
        </Paper>
      </Box>

      <Drawer
        anchor="right"
        open={Boolean(drawerRef)}
        onClose={() => setDrawerRef('')}
        PaperProps={{ sx: { width: { xs: '100%', sm: 460 }, p: 3 } }}
      >
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
          <Typography variant="h5">引述 [{drawerRef}]</Typography>
          <IconButton size="small" onClick={() => setDrawerRef('')} aria-label="关闭引述浮窗">
            <Close />
          </IconButton>
        </Box>
        <Divider sx={{ mb: 2 }} />
        {drawerItems.map((item, index) => (
          <Box key={`${item.source_url}-${index}`} sx={{ mb: 3 }}>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mb: 1 }}>
              {item.source_type && <Chip size="small" label={item.source_type} />}
              {item.location && <Chip size="small" variant="outlined" label={item.location} />}
            </Box>
            {item.quote && (
              <Paper variant="outlined" sx={{ p: 2, bgcolor: 'action.hover', borderRadius: 2 }}>
                <Typography variant="body2" sx={{ lineHeight: 1.9, whiteSpace: 'pre-wrap' }}>
                  {item.quote}
                </Typography>
              </Paper>
            )}
            <Typography variant="body2" sx={{ mt: 1.5, fontWeight: 600 }}>
              {item.title || item.archive_title || item.source_url}
            </Typography>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', overflowWrap: 'anywhere', wordBreak: 'break-all', mt: 0.5 }}>
              {item.source_url}
            </Typography>
            <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', mt: 1.5 }}>
              {item.archive_theme && item.archive_id && (
                <Button
                  size="small" startIcon={<Description />}
                  onClick={() => { setDrawerRef(''); openArchive(item.archive_theme!, item.archive_id!) }}
                >
                  浏览档案库原文
                </Button>
              )}
              {item.artifact_id && (
                <Button
                  size="small" variant="outlined" startIcon={<FolderOpen />}
                  onClick={() => openCitationArtifact(item.artifact_id!)}
                >
                  浏览研究附件
                </Button>
              )}
              {safeExternal(item.source_url) && (
                <Button
                  size="small" variant="outlined" startIcon={<OpenInNew />}
                  href={safeExternal(item.source_url)} target="_blank" rel="noopener noreferrer"
                >
                  访问来源网址
                </Button>
              )}
            </Box>
          </Box>
        ))}
        {!drawerItems.length && (
          <Typography variant="body2" color="text.secondary">该引述暂无摘录内容。</Typography>
        )}
      </Drawer>
      <ArtifactPreviewDialog
        artifact={previewArtifact}
        onClose={() => setPreviewArtifact(null)}
      />
    </Box>
  )
}
