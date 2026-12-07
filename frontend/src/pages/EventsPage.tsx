import { useEffect, useState, type ReactElement } from 'react'
import {
  Box, Button, Chip, Grid, MenuItem, Paper, Select, TextField, Typography,
} from '@mui/material'
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import api from '../api/client'
import GuideNote from '../components/GuideNote'

interface EventItem {
  event_id: string
  canonical_title: string
  category: string
  series_id: string | null
  start_date: string | null
  end_date: string | null
  date_precision: string
  importance: string
  source_count: number
  summary: string
  summary_llm?: string
  summary_model?: string
  summary_at?: string
  summary_status?: string
}

const PAGE_SIZE = 50

const EVENT_NOTES = [
  '事件由五个只读归档库的原始文档经规则抽取生成；发生日期优先取正文首句或落款，无法判断时回退到发布时间，并保留多个候选日期。',
  '列表中的简短文字是正文前 300 字预览（summary）；带“模型摘要”标记的条目另有本地 Qwen 生成的摘要草稿，记录模型名与生成时间。',
  '人物角色仅在名册命中且有显式姓名句式时自动生成；宽正则证据进入复核队列，不会自动写成人物关系。',
  '关联边由同系列或标题相似度推断，每条边都保留原文证据；点击条目可在详情中查看来源文档与关联事件。',
  '每条事件旁的“图谱ID”即事件的稳定 event_id，可在关系图谱中作为中心节点展开局部子图。',
  '“按模型筛选”按 summary_model 精确匹配摘要生成模型；“按主题筛选”归档主题，二者可与“仅看已摘要”“按摘要生成时间”组合使用。',
  '事件可见性由来源材料派生：任一来源材料可见则事件可见；全部来源不可见时事件不进入列表。',
  '摘要按批次逐步生成：用“仅看已摘要”与“按摘要生成时间”可查看当前进度；未生成摘要的事件仍会显示原始预览。',
]

export default function EventsPage(): ReactElement {
  const navigate = useNavigate()
  const location = useLocation()
  const [params] = useSearchParams()
  const [items, setItems] = useState<EventItem[]>([])
  const [keyword, setKeyword] = useState('')
  const [category, setCategory] = useState('')
  const [series, setSeries] = useState('')
  const [seriesList, setSeriesList] = useState<string[]>([])
  const [onlySummarized, setOnlySummarized] = useState(false)
  const [summaryModels, setSummaryModels] = useState<{ model: string; count: number }[]>([])
  const [themeList, setThemeList] = useState<{ slug: string; name: string }[]>([])
  const [selectedTheme, setSelectedTheme] = useState(() => params.get('theme') || '')
  const [selectedModel, setSelectedModel] = useState(() => params.get('summary_model') || '')
  const [sort, setSort] = useState('date')
  const [offset, setOffset] = useState(0)
  const [total, setTotal] = useState(0)

  useEffect(() => {
    api.get('/api/v1/series').then((r) => setSeriesList(r.data.data.items.map((s: { series_id: string }) => s.series_id))).catch(() => undefined)
    api.get('/api/v1/summary-models').then((r) => setSummaryModels(r.data.data.items)).catch(() => setSummaryModels([]))
    api.get('/api/themes').then((r) => setThemeList(r.data.themes || [])).catch(() => setThemeList([]))
  }, [])

  const load = async (nextOffset = offset) => {
    const params: Record<string, string | number | boolean> = {
      limit: PAGE_SIZE, offset: nextOffset,
      only_summarized: onlySummarized, sort,
    }
    if (selectedModel) params.summary_model = selectedModel
    if (selectedTheme) params.theme = selectedTheme
    if (keyword) params.keyword = keyword
    if (category) params.category = category
    if (series) params.series = series
    const response = await api.get('/api/v1/events', { params })
    setItems(response.data.data.items)
    setTotal(response.data.data.total ?? 0)
    setOffset(nextOffset)
  }

  const applyFilter = () => { void load(0) }

  useEffect(() => { void load(0) }, [onlySummarized, sort, selectedModel, selectedTheme])

  const groups = items.reduce<Record<string, EventItem[]>>((acc, item) => {
    const key = (item.start_date || (sort === 'summary' && item.summary_at
      ? `摘要 ${item.summary_at.slice(0, 10)}` : '未知')).slice(0, 7)
    acc[key] = acc[key] || []
    acc[key].push(item)
    return acc
  }, {})

  const page = Math.floor(offset / PAGE_SIZE) + 1
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2, flexWrap: 'wrap' }}>
        <Typography variant="h1">事件时间轴</Typography>
        <Typography variant="body2" color="text.secondary">
          当前页 {items.length} 条 · 符合条件共 {total.toLocaleString()} 条
        </Typography>
      </Box>
      <GuideNote title="事件如何产生、日期与摘要从何而来" items={EVENT_NOTES} />

      <Paper sx={{ p: 2 }}>
        <Grid container spacing={1.5} alignItems="center">
          <Grid item xs={12} md={4}>
            <TextField label="关键词" value={keyword} onChange={(e) => setKeyword(e.target.value)} fullWidth size="small" />
          </Grid>
          <Grid item xs={12} md={3}>
            <Select value={category} onChange={(e) => setCategory(e.target.value)} fullWidth size="small" displayEmpty>
              <MenuItem value="">全部类别</MenuItem>
              {['校庆与纪念', '技能与竞赛', '产教融合与合作', '数字与智能化', '教学改革与质量', '师资与荣誉', '学生与思政', '文化体育与艺术', '招生就业与校友', '社会服务与乡村振兴', '治理与管理'].map((item) => (
                <MenuItem key={item} value={item}>{item}</MenuItem>
              ))}
            </Select>
          </Grid>
          <Grid item xs={12} md={3}>
            <Select value={series} onChange={(e) => setSeries(e.target.value)} fullWidth size="small" displayEmpty>
              <MenuItem value="">全部系列</MenuItem>
              {seriesList.map((item) => <MenuItem key={item} value={item}>{item}</MenuItem>)}
            </Select>
          </Grid>
          <Grid item xs={12} md={2}>
            <Button variant="contained" fullWidth onClick={applyFilter}>筛选</Button>
          </Grid>
          <Grid item xs={12} md={4}>
            <Select value={sort} onChange={(e) => setSort(e.target.value)} fullWidth size="small">
              <MenuItem value="date">按事件发生时间</MenuItem>
              <MenuItem value="summary">按摘要生成时间</MenuItem>
            </Select>
          </Grid>
          <Grid item xs={12} md={4}>
            <Select value={selectedModel} onChange={(e) => setSelectedModel(e.target.value)} fullWidth size="small" displayEmpty>
              <MenuItem value="">全部摘要模型</MenuItem>
              {summaryModels.map((item) => (
                <MenuItem key={item.model} value={item.model}>{item.model}（{item.count}）</MenuItem>
              ))}
            </Select>
          </Grid>
          <Grid item xs={12} md={4}>
            <Select value={selectedTheme} onChange={(e) => setSelectedTheme(e.target.value)} fullWidth size="small" displayEmpty>
              <MenuItem value="">全部主题</MenuItem>
              {themeList.map((item) => (
                <MenuItem key={item.slug} value={item.slug}>{item.name || item.slug}</MenuItem>
              ))}
            </Select>
          </Grid>
          <Grid item xs={12} md={12}>
            <Chip
              label={onlySummarized ? '仅看已生成摘要' : '显示全部事件'}
              color={onlySummarized ? 'primary' : 'default'}
              variant={onlySummarized ? 'filled' : 'outlined'}
              onClick={() => setOnlySummarized((v) => !v)}
              sx={{ cursor: 'pointer' }}
            />
          </Grid>
        </Grid>
      </Paper>

      {Object.entries(groups).sort(([a], [b]) => b.localeCompare(a)).map(([month, group]) => (
        <Paper key={month} sx={{ p: 2 }}>
          <Typography variant="h5" sx={{ mb: 1.5, color: 'secondary.main' }}>{month}</Typography>
          {group.map((item) => (
            <Box key={item.event_id} onClick={() => navigate(`/events/${item.event_id}`, { state: { background: location } })} sx={{ display: 'grid', gap: 0.4, py: 1, borderTop: '1px solid var(--jw-divider)', cursor: 'pointer', '&:hover': { bgcolor: 'action.hover' } }}>
              <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', flexWrap: 'wrap' }}>
                <Chip size="small" label={item.importance} variant={item.importance === 'S' || item.importance === 'A' ? 'filled' : 'outlined'} />
                <Typography variant="body2" sx={{ flexGrow: 1, fontWeight: 550 }}>{item.canonical_title}</Typography>
                {item.summary_llm && <Chip size="small" color="success" variant="outlined" label={`模型摘要 · ${String(item.summary_model || '').slice(0, 18)}`} />}
                <Typography variant="caption" color="text.secondary">{item.category}</Typography>
                {item.series_id && <Chip size="small" variant="outlined" label={item.series_id} />}
                <Typography variant="caption" color="text.secondary">{item.source_count} 来源</Typography>
                <Button
                  size="small"
                  sx={{ p: 0, minWidth: 0, fontFamily: 'monospace', fontSize: 11 }}
                  onClick={(event) => {
                    event.stopPropagation()
                    navigate(`/graph?center=${encodeURIComponent(item.event_id)}&type=event`)
                  }}
                >
                  图谱ID {item.event_id.slice(0, 10)}…
                </Button>
              </Box>
              <Typography variant="caption" color="text.secondary" sx={{ pl: 0.5 }}>
                {(item.summary_llm || item.summary || '').slice(0, 150)}
              </Typography>
            </Box>
          ))}
        </Paper>
      ))}

      <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center', justifyContent: 'center' }}>
        <Button size="small" disabled={offset === 0} onClick={() => void load(Math.max(0, offset - PAGE_SIZE))}>上一页</Button>
        <Typography variant="caption">{page} / {pages}</Typography>
        <Button size="small" disabled={offset + PAGE_SIZE >= total} onClick={() => void load(offset + PAGE_SIZE)}>下一页</Button>
      </Box>
    </Box>
  )
}
