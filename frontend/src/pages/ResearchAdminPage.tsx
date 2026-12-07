import { useEffect, useState, type ReactElement } from 'react'
import {
  Alert, Box, Button, Chip, Divider, MenuItem, Paper, Select, Table, TableBody,
  TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material'
import api from '../api/client'
import { describeApiError } from '../utils/apiError'
import GuideNote from '../components/GuideNote'
import AdminSubNav from '../components/AdminSubNav'
import { useFeatures } from '../context/FeaturesContext'

interface Category {
  slug: string
  name: string
  description: string
  visibility: string
  sort_order: number
}

interface Report {
  slug: string
  title: string
  category_slug: string
  visibility: string
  enabled: number
  updated_at: string
}

interface Version {
  id: number
  version_label: string
  status: string
  changelog: string
  source_count: number
  published_at: string
  md_path: string
}

const ARTIFACT_KINDS = [
  { value: 'csv', label: '索引表 CSV' },
  { value: 'json', label: '统计 JSON' },
  { value: 'source', label: '权威来源' },
  { value: 'scan', label: '史料扫描' },
  { value: 'html', label: 'HTML 阅读版' },
  { value: 'doc', label: '文档' },
  { value: 'image', label: '图片' },
  { value: 'other', label: '其他' },
]

const VISIBILITY = [
  { value: 'hidden', label: '隐藏（仅管理员）' },
  { value: 'authenticated', label: '登录后可见' },
  { value: 'public', label: '免登录公开' },
]

export default function ResearchAdminPage(): ReactElement {
  const [categories, setCategories] = useState<Category[]>([])
  const [reports, setReports] = useState<Report[]>([])
  const [draftCats, setDraftCats] = useState<Record<string, string>>({})
  const [draftReports, setDraftReports] = useState<Record<string, string>>({})
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const { reload: reloadFeatures } = useFeatures()
  const [register, setRegister] = useState({ slug: '', title: '', md_path: '', category: '' })
  const [selectedSlug, setSelectedSlug] = useState('')
  const [versions, setVersions] = useState<Version[]>([])
  const [newArtifact, setNewArtifact] = useState({
    kind: 'source', title: '', path: '', url: '', description: '',
    version_id: '' as number | '',
  })

  const loadVersions = async (slug: string) => {
    const response = await api.get(
      `/api/v1/admin/research/reports/${encodeURIComponent(slug)}/versions`,
    )
    setVersions(response.data.data.items as Version[])
  }

  useEffect(() => {
    if (!selectedSlug) return
    void loadVersions(selectedSlug).catch(() => setVersions([]))
  }, [selectedSlug])

  const load = async () => {
    const [catRes, reportRes] = await Promise.all([
      api.get('/api/v1/admin/research/categories'),
      api.get('/api/v1/admin/research/reports'),
    ])
    const cats = catRes.data.data.items as Category[]
    const reps = reportRes.data.data.items as Report[]
    setCategories(cats)
    setReports(reps)
    if (!selectedSlug && reps.length) setSelectedSlug(reps[0].slug)
    setDraftCats(Object.fromEntries(cats.map((c) => [c.slug, c.visibility])))
    setDraftReports(Object.fromEntries(reps.map((r) => [r.slug, r.visibility])))
  }

  useEffect(() => { void load().catch(() => setError('加载失败（需要 admin 权限）')) }, [])

  const saveVisibility = async (kind: 'category' | 'report') => {
    setBusy(true)
    setError('')
    try {
      const draft = kind === 'category' ? draftCats : draftReports
      const original = kind === 'category'
        ? Object.fromEntries(categories.map((c) => [c.slug, c.visibility]))
        : Object.fromEntries(reports.map((r) => [r.slug, r.visibility]))
      const groups: Record<string, string[]> = {}
      Object.entries(draft).forEach(([slug, value]) => {
        if (value !== original[slug]) {
          (groups[value] ||= []).push(slug)
        }
      })
      for (const [visibility, slugs] of Object.entries(groups)) {
        const endpoint = kind === 'category' ? 'categories' : 'reports'
        await api.post(`/api/v1/admin/research/${endpoint}/visibility`, { visibility, slugs })
      }
      setMessage(`已更新 ${Object.values(groups).reduce((n, list) => n + list.length, 0)} 项可见性`)
      await load()
      await reloadFeatures()
    } catch (err: unknown) {
      setError(describeApiError(err, '可见性保存失败'))
    } finally {
      setBusy(false)
    }
  }

  const refresh = async () => {
    setBusy(true)
    try {
      const response = await api.post('/api/v1/admin/reports/refresh')
      setMessage(`刷新完成：${JSON.stringify(response.data.data)}`)
      await load()
    } catch {
      setError('刷新失败')
    } finally {
      setBusy(false)
    }
  }

  const doRegister = async () => {
    if (!register.slug || !register.md_path) return
    setBusy(true)
    try {
      await api.post('/api/v1/admin/reports/register', register)
      setMessage('研究报告已注册')
      setRegister({ slug: '', title: '', md_path: '', category: '' })
      await load()
    } catch {
      setError('注册失败，请检查路径与唯一标识')
    } finally {
      setBusy(false)
    }
  }

  const doSetOfficial = async (slug: string, versionId: number) => {
    setBusy(true)
    setError('')
    try {
      await api.post(
        `/api/v1/admin/research/reports/${encodeURIComponent(slug)}/versions/${versionId}/official`,
      )
      setMessage('已设为正式版')
      await loadVersions(slug)
      await load()
    } catch {
      setError('设置正式版失败')
    } finally {
      setBusy(false)
    }
  }

  const doAddArtifact = async () => {
    if (!selectedSlug || !newArtifact.title) return
    setBusy(true)
    setError('')
    try {
      await api.post(
        `/api/v1/admin/research/reports/${encodeURIComponent(selectedSlug)}/artifacts`,
        { ...newArtifact, version_id: newArtifact.version_id === '' ? null : newArtifact.version_id },
      )
      setMessage('相关件已添加')
      setNewArtifact({ kind: 'source', title: '', path: '', url: '', description: '', version_id: '' })
      await load()
    } catch {
      setError('相关件添加失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2 }}>
        <Typography variant="h1">研究报告管理</Typography>
        <Typography variant="body2" color="text.secondary">
          控制分类与报告的可见性；hidden 仅管理员可见，authenticated 登录后可见
        </Typography>
      </Box>
      <AdminSubNav />
      <GuideNote items={[
        '报告来自 RESEARCH_DIRS 指定目录下的 Markdown，新增后点击「刷新目录」即可入导航，无需改代码。',
        '分类与报告各有 hidden / authenticated / public 三级可见性，最终取更严格者；hidden 仅管理员可见，public 免登录可见。',
        '引用按 source_url 回链归档原文；修改可见性后建议用对应角色账号验证实际效果。',
        '批量保存会逐条写入审计；单篇注册用于目录外报告，需填写标题、路径与分类。',
        'v2 发布流程：保持原 .md 文件名不变 → 更新同名 .meta.json 的 version/status/changelog → 点击「刷新研究目录」→ 在版本表选择报告 → 找到 v2 → 点击「设为正式版」。',
        '刷新只登记版本，不会自动切换正式版；一个报告只有一个正式版，切换后旧正式版会变为历史版。',
        '不要把 v2 另存为 _v2.md，否则会生成新报告，而不是原报告的新版本。',
        '相关件挂在具体版本下，留空 version_id 表示所有版本共享；报告详情页的相关件 Tab 按版本展示。',
      ]} />
      {error && <Alert severity="error">{error}</Alert>}
      {message && <Alert severity="success" onClose={() => setMessage('')}>{message}</Alert>}

      <Paper sx={{ p: 2, display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
        <Button variant="contained" disabled={busy} onClick={() => void refresh()}>刷新研究目录</Button>
        <Chip size="small" label={`${categories.length} 个分类`} />
        <Chip size="small" variant="outlined" label={`${reports.length} 篇报告`} />
      </Paper>

      <Paper sx={{ overflowX: 'auto' }}>
        <Box sx={{ p: 2, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <Typography variant="h5">分类可见性</Typography>
          <Button size="small" variant="outlined" disabled={busy} onClick={() => void saveVisibility('category')}>保存分类变更</Button>
        </Box>
        <Table size="small">
          <TableHead><TableRow>
            <TableCell>分类</TableCell><TableCell>说明</TableCell><TableCell>排序</TableCell><TableCell>可见性</TableCell>
          </TableRow></TableHead>
          <TableBody>
            {categories.map((item) => (
              <TableRow key={item.slug}>
                <TableCell>{item.name}<Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>{item.slug}</Typography></TableCell>
                <TableCell>{item.description || '—'}</TableCell>
                <TableCell>{item.sort_order}</TableCell>
                <TableCell>
                  <Select
                    size="small" value={draftCats[item.slug] || item.visibility}
                    onChange={(e) => setDraftCats((prev) => ({ ...prev, [item.slug]: e.target.value }))}
                  >
                    {VISIBILITY.map((v) => <MenuItem key={v.value} value={v.value}>{v.label}</MenuItem>)}
                  </Select>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Paper>

      <Paper sx={{ overflowX: 'auto' }}>
        <Box sx={{ p: 2, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <Typography variant="h5">报告可见性</Typography>
          <Button size="small" variant="outlined" disabled={busy} onClick={() => void saveVisibility('report')}>保存报告变更</Button>
        </Box>
        <Table size="small">
          <TableHead><TableRow>
            <TableCell>报告</TableCell><TableCell>分类</TableCell><TableCell>状态</TableCell><TableCell>可见性</TableCell>
          </TableRow></TableHead>
          <TableBody>
            {reports.map((item) => (
              <TableRow key={item.slug}>
                <TableCell>{item.title}<Typography variant="caption" color="text.secondary" sx={{ display: 'block' }}>{item.slug}</Typography></TableCell>
                <TableCell><Chip size="small" label={item.category_slug} /></TableCell>
                <TableCell>{item.enabled ? '启用' : '停用'}</TableCell>
                <TableCell>
                  <Select
                    size="small" value={draftReports[item.slug] || item.visibility}
                    onChange={(e) => setDraftReports((prev) => ({ ...prev, [item.slug]: e.target.value }))}
                  >
                    {VISIBILITY.map((v) => <MenuItem key={v.value} value={v.value}>{v.label}</MenuItem>)}
                  </Select>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Paper>

      <Paper sx={{ p: 2, display: 'grid', gap: 1.5 }}>
        <Alert severity="info">
          v2 发布流程：保持原 Markdown 文件名不变，更新同名 .meta.json 的 version/status/changelog；点击「刷新研究目录」后，在此选择报告、找到 v2 并点击「设为正式版」。刷新不会自动切换正式版。
        </Alert>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, flexWrap: 'wrap' }}>
          <Typography variant="h5">版本与相关件管理</Typography>
          <Select
            size="small" value={selectedSlug}
            onChange={(e) => setSelectedSlug(e.target.value)}
            sx={{ minWidth: 360 }}
          >
            {reports.map((item) => (
              <MenuItem key={item.slug} value={item.slug}>{item.title}</MenuItem>
            ))}
          </Select>
        </Box>

        <Table size="small">
          <TableHead><TableRow>
            <TableCell>版本</TableCell><TableCell>状态</TableCell>
            <TableCell>引用数</TableCell><TableCell>源文件</TableCell><TableCell>操作</TableCell>
          </TableRow></TableHead>
          <TableBody>
            {versions.map((v) => (
              <TableRow key={v.id}>
                <TableCell>{v.version_label}</TableCell>
                <TableCell>
                  <Chip
                    size="small"
                    color={v.status === 'official' ? 'primary' : 'default'}
                    label={v.status === 'official' ? '正式版' : v.status === 'archived' ? '历史版' : v.status}
                  />
                </TableCell>
                <TableCell>{v.source_count}</TableCell>
                <TableCell sx={{ maxWidth: 380, overflowWrap: 'anywhere', wordBreak: 'break-all' }}>
                  <Typography variant="caption" color="text.secondary">{v.md_path}</Typography>
                </TableCell>
                <TableCell>
                  <Button
                    size="small" disabled={busy || v.status === 'official'}
                    onClick={() => void doSetOfficial(selectedSlug, v.id)}
                  >
                    设为正式版
                  </Button>
                </TableCell>
              </TableRow>
            ))}
            {!versions.length && (
              <TableRow><TableCell colSpan={5}>暂无版本记录，点击「刷新研究目录」生成。</TableCell></TableRow>
            )}
          </TableBody>
        </Table>

        <Divider sx={{ my: 0.5 }} />
        <Typography variant="h6">新增相关件</Typography>
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'repeat(2, minmax(0, 1fr))' }, gap: 1.5 }}>
          <TextField
            select size="small" label="类型" value={newArtifact.kind}
            onChange={(e) => setNewArtifact({ ...newArtifact, kind: e.target.value })}
          >
            {ARTIFACT_KINDS.map((k) => <MenuItem key={k.value} value={k.value}>{k.label}</MenuItem>)}
          </TextField>
          <TextField
            size="small" label="标题" value={newArtifact.title}
            onChange={(e) => setNewArtifact({ ...newArtifact, title: e.target.value })}
          />
          <TextField
            size="small" label="本地路径" value={newArtifact.path}
            onChange={(e) => setNewArtifact({ ...newArtifact, path: e.target.value })}
          />
          <TextField
            size="small" label="外部链接" value={newArtifact.url}
            onChange={(e) => setNewArtifact({ ...newArtifact, url: e.target.value })}
          />
          <TextField
            size="small" label="说明" value={newArtifact.description}
            onChange={(e) => setNewArtifact({ ...newArtifact, description: e.target.value })}
          />
          <TextField
            select size="small" label="归属版本（留空则所有版本可见）"
            value={newArtifact.version_id}
            onChange={(e) => setNewArtifact({ ...newArtifact, version_id: e.target.value === '' ? '' : Number(e.target.value) })}
          >
            <MenuItem value="">不限版本</MenuItem>
            {versions.map((v) => <MenuItem key={v.id} value={v.id}>{v.version_label}</MenuItem>)}
          </TextField>
        </Box>
        <Button variant="contained" disabled={busy || !selectedSlug || !newArtifact.title} onClick={() => void doAddArtifact()} sx={{ justifySelf: 'start' }}>
          添加相关件
        </Button>
      </Paper>

      <Paper sx={{ p: 2, display: 'grid', gap: 1.5, maxWidth: 720 }}>
        <Typography variant="h5">注册新报告</Typography>
        <TextField size="small" label="唯一标识 slug" value={register.slug} onChange={(e) => setRegister({ ...register, slug: e.target.value })} />
        <TextField size="small" label="标题" value={register.title} onChange={(e) => setRegister({ ...register, title: e.target.value })} />
        <TextField size="small" label="Markdown 路径（相对 archive_root）" value={register.md_path} onChange={(e) => setRegister({ ...register, md_path: e.target.value })} />
        <TextField size="small" label="分类（留空取上级目录名）" value={register.category} onChange={(e) => setRegister({ ...register, category: e.target.value })} />
        <Button variant="contained" disabled={busy} onClick={() => void doRegister()} sx={{ justifySelf: 'start' }}>注册</Button>
      </Paper>
    </Box>
  )
}
