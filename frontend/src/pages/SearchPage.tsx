import { useCallback, useEffect, useState, type ReactElement } from 'react'
import {
  Alert, Box, Button, Checkbox, Chip, FormControlLabel, Grid, MenuItem,
  Pagination, Paper, Select, Table, TableBody, TableCell, TableHead,
  TableRow, TextField, Typography,
} from '@mui/material'
import { useLocation, useNavigate } from 'react-router-dom'
import api from '../api/client'
import GuideNote from '../components/GuideNote'

interface ThemeInfo {
  slug: string
  name: string
  stats: { total: number; first: string | null; last: string | null; errors: number }
}
interface ArticleItem {
  id: number
  title: string
  publisher: string
  publish_time: string
  excerpt: string
  theme: string
  theme_name: string
  error: string | null
  view_count: number
}
interface SearchResponse {
  items: ArticleItem[]
  total: number
  pages: number
  has_more: boolean
  page: number
  size: number
}

export default function SearchPage(): ReactElement {
  const navigate = useNavigate()
  const location = useLocation()
  const [themes, setThemes] = useState<ThemeInfo[]>([])
  const [publishers, setPublishers] = useState<string[]>([])
  const [q, setQ] = useState('')
  const [theme, setTheme] = useState('')
  const [publisher, setPublisher] = useState('')
  const [yearFrom, setYearFrom] = useState('')
  const [yearTo, setYearTo] = useState('')
  const [attach, setAttach] = useState(false)
  const [onlyError, setOnlyError] = useState(false)
  const [sort, setSort] = useState('new')
  const [page, setPage] = useState(1)
  const [data, setData] = useState<SearchResponse | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    api.get('/api/themes')
      .then((response) => setThemes(response.data.themes))
      .catch(() => setError('主题列表加载失败'))
  }, [])

  useEffect(() => {
    api.get('/api/publishers', { params: theme ? { theme } : {} })
      .then((response) => setPublishers(response.data.publishers))
      .catch(() => undefined)
  }, [theme])

  const runSearch = useCallback(
    async (targetPage: number) => {
      setLoading(true)
      setError('')
      try {
        const params: Record<string, string | number> = {
          q, publisher, year_from: yearFrom, year_to: yearTo,
          attach: attach ? 1 : 0, error: onlyError ? 1 : 0,
          sort, page: targetPage, size: 20,
        }
        if (theme) {
          params.theme = theme
          params.scope = 'theme'
        }
        const response = await api.get('/api/search', { params })
        setData(response.data)
        setPage(targetPage)
      } catch {
        setError('检索失败，请稍后重试')
      } finally {
        setLoading(false)
      }
    },
    [q, publisher, theme, yearFrom, yearTo, attach, onlyError, sort],
  )

  useEffect(() => {
    void runSearch(1)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [theme])

  const totalDocs = themes.reduce((sum, item) => sum + item.stats.total, 0)

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2 }}>
        <Typography variant="h1">资料检索</Typography>
      </Box>
      <GuideNote title="检索范围与结果来源" items={[
        '检索直接读取各主题归档库的只读 SQLite 副本，不修改原始网页与附件。',
        '关键词优先走 FTS5 全文索引，未命中时退回标题/正文 LIKE 匹配；主题、发布者、年份、附件与异常筛选在 SQL 层完成。',
        '结果是文档级记录，点击可查看正文、附件清单与原始页面链接；正文中的旧主机图片已映射到本地附件。',
        '事件、人物、研究报告是这些文档的下游衍生数据，可通过左侧导航进入对应视图。',
      ]} />

      <Grid container spacing={1.5}>
        {themes.map((item) => (
          <Grid item xs={12} sm={6} md={3} key={item.slug}>
            <Paper sx={{ p: 1.5, cursor: 'pointer', borderColor: theme === item.slug ? 'primary.main' : undefined }} onClick={() => setTheme(theme === item.slug ? '' : item.slug)}>
              <Typography variant="body2" sx={{ fontWeight: 600 }}>{item.name}</Typography>
              <Typography variant="caption" color="text.secondary">
                {item.stats.total.toLocaleString()} 篇 · {item.stats.first || '—'} 至 {item.stats.last || '—'}
              </Typography>
            </Paper>
          </Grid>
        ))}
      </Grid>

      <Paper sx={{ p: 2 }}>
        <Grid container spacing={1.5} alignItems="center">
          <Grid item xs={12} md={3}>
            <TextField label="关键词" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && void runSearch(1)} fullWidth size="small" />
          </Grid>
          <Grid item xs={12} md={2}>
            <Select value={theme} onChange={(e) => setTheme(e.target.value)} fullWidth size="small" displayEmpty>
              <MenuItem value="">全部主题</MenuItem>
              {themes.map((item) => <MenuItem key={item.slug} value={item.slug}>{item.name}</MenuItem>)}
            </Select>
          </Grid>
          <Grid item xs={12} md={2}>
            <Select value={publisher} onChange={(e) => setPublisher(e.target.value)} fullWidth size="small" displayEmpty>
              <MenuItem value="">全部发布者</MenuItem>
              {publishers.map((item) => <MenuItem key={item} value={item}>{item}</MenuItem>)}
            </Select>
          </Grid>
          <Grid item xs={6} md={1.5}>
            <TextField label="起始年" value={yearFrom} onChange={(e) => setYearFrom(e.target.value)} fullWidth size="small" placeholder="2006" />
          </Grid>
          <Grid item xs={6} md={1.5}>
            <TextField label="截止年" value={yearTo} onChange={(e) => setYearTo(e.target.value)} fullWidth size="small" placeholder="2026" />
          </Grid>
          <Grid item xs={6} md={1.5}>
            <Select value={sort} onChange={(e) => setSort(e.target.value)} fullWidth size="small">
              <MenuItem value="new">时间新→旧</MenuItem>
              <MenuItem value="old">时间旧→新</MenuItem>
              <MenuItem value="views">浏览数</MenuItem>
            </Select>
          </Grid>
          <Grid item xs={6} md={1}>
            <Button variant="contained" onClick={() => void runSearch(1)} disabled={loading} fullWidth>检索</Button>
          </Grid>
          <Grid item xs={12}>
            <FormControlLabel control={<Checkbox size="small" checked={attach} onChange={(e) => setAttach(e.target.checked)} />} label="仅有附件" />
            <FormControlLabel control={<Checkbox size="small" checked={onlyError} onChange={(e) => setOnlyError(e.target.checked)} />} label="仅采集异常" />
          </Grid>
        </Grid>
      </Paper>

      {error && <Alert severity="error">{error}</Alert>}

      <Paper>
        <Box sx={{ p: 1.5, display: 'flex', alignItems: 'center', gap: 1 }}>
          <Typography variant="body2">检索结果</Typography>
          {data && <Chip size="small" label={`共 ${data.total.toLocaleString()} 条`} />}
          {loading && <Typography variant="caption" color="text.secondary">载入中…</Typography>}
        </Box>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell sx={{ width: '46%' }}>标题</TableCell>
              <TableCell>主题</TableCell>
              <TableCell>发布者</TableCell>
              <TableCell>发布时间</TableCell>
              <TableCell>状态</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {(data?.items || []).map((item) => (
              <TableRow
                key={`${item.theme}-${item.id}`}
                hover
                sx={{ cursor: 'pointer' }}
                onClick={() => navigate(`/article/${item.theme}/${item.id}`, {
                  state: { background: location },
                })}
              >
                <TableCell>
                  <Typography variant="body2" sx={{ fontWeight: 550 }}>{item.title}</Typography>
                  <Typography variant="caption" color="text.secondary">{item.excerpt}</Typography>
                </TableCell>
                <TableCell><Chip size="small" variant="outlined" label={item.theme_name} /></TableCell>
                <TableCell>{item.publisher || '—'}</TableCell>
                <TableCell>{item.publish_time || '—'}</TableCell>
                <TableCell>{item.error ? <Chip size="small" color="warning" label="异常" /> : '—'}</TableCell>
              </TableRow>
            ))}
            {!data?.items.length && !loading && (
              <TableRow><TableCell colSpan={5} align="center">暂无结果</TableCell></TableRow>
            )}
          </TableBody>
        </Table>
        {data && data.pages > 1 && (
          <Box sx={{ p: 2, display: 'flex', justifyContent: 'center' }}>
            <Pagination count={data.pages} page={page} onChange={(_, value) => void runSearch(value)} size="small" color="primary" />
          </Box>
        )}
      </Paper>
    </Box>
  )
}
