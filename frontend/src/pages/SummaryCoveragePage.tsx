import { useEffect, useState, type ReactElement } from 'react'
import {
  Alert, Box, Button, Chip, LinearProgress, Paper, Table, TableBody,
  TableCell, TableHead, TableRow, ToggleButton, ToggleButtonGroup, Typography,
} from '@mui/material'
import { useNavigate } from 'react-router-dom'
import api from '../api/client'
import DataNote from '../components/DataNote'
import AdminSubNav from '../components/AdminSubNav'

interface CoverageItem {
  theme: string
  total: number
  done: number
  percent: number
  last_generated: string
  models: { model: string; count: number }[]
}

interface ProfileItem {
  profile: string
  count: number
  last_generated: string
}

interface ModelItem {
  model: string
  count: number
  themes: number
  last_generated: string
}

interface CoverageData {
  basis: string
  summary: { total: number; done: number; percent: number; last_generated: string }
  themes: CoverageItem[]
  models: ModelItem[]
  profiles: ProfileItem[]
  matrix: { models: string[]; rows: Record<string, string | number>[] }
}

const NOTES = [
  '主口径为“文档”：分母是各主题归档文档数（source_state / event_occurrences），分子是映射事件已有模型摘要的文档数。可切换为“事件”口径查看去重后的事件覆盖。',
  '摘要按事件生成并保存为 draft；一篇文档对应一个事件，多篇文档也可能合并到同一事件，因此两种口径的数字不同均属正常。',
  '原文指纹变化后需重新生成摘要；正在运行的任务在提交事务前不会计入本看板。',
  '点击主题或模型可跳转到事件时间轴并自动筛选，便于逐条核对摘要与原文。',
]

export default function SummaryCoveragePage(): ReactElement {
  const navigate = useNavigate()
  const [basis, setBasis] = useState('document')
  const [data, setData] = useState<CoverageData | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    setError('')
    api.get('/api/v1/admin/llm/coverage', { params: { basis } })
      .then((r) => setData(r.data.data))
      .catch(() => setError('覆盖统计加载失败（需要 admin 权限）'))
  }, [basis])

  if (error) return <Alert severity="error">{error}</Alert>
  if (!data) return <Typography>加载中…</Typography>

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
        <Typography variant="h1">摘要覆盖看板</Typography>
        <ToggleButtonGroup
          size="small" exclusive value={basis}
          onChange={(_event, value) => value && setBasis(value)}
        >
          <ToggleButton value="document">文档口径</ToggleButton>
          <ToggleButton value="event">事件口径</ToggleButton>
        </ToggleButtonGroup>
      </Box>
      <AdminSubNav />
      <DataNote title="统计口径与数据关系" items={NOTES} />

      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: 'repeat(4,1fr)' }, gap: 1.5 }}>
        <Paper sx={{ p: 2 }}><Typography variant="caption" color="text.secondary">总{basis === 'event' ? '事件' : '文档'}</Typography><Typography variant="h4">{data.summary.total.toLocaleString()}</Typography></Paper>
        <Paper sx={{ p: 2 }}><Typography variant="caption" color="text.secondary">已摘要</Typography><Typography variant="h4" color="primary.main">{data.summary.done.toLocaleString()}</Typography></Paper>
        <Paper sx={{ p: 2 }}><Typography variant="caption" color="text.secondary">覆盖率</Typography><Typography variant="h4">{data.summary.percent}%</Typography></Paper>
        <Paper sx={{ p: 2 }}><Typography variant="caption" color="text.secondary">最近生成</Typography><Typography variant="body2">{data.summary.last_generated || '—'}</Typography></Paper>
      </Box>

      <Paper sx={{ overflowX: 'auto' }}>
        <Box sx={{ p: 2 }}><Typography variant="h5">按主题覆盖</Typography></Box>
        <Table size="small">
          <TableHead><TableRow>
            <TableCell>主题</TableCell><TableCell>总数</TableCell><TableCell>已摘要</TableCell>
            <TableCell sx={{ minWidth: 180 }}>覆盖率</TableCell><TableCell>模型分布</TableCell><TableCell>最近生成</TableCell>
          </TableRow></TableHead>
          <TableBody>
            {data.themes.map((item) => (
              <TableRow
                key={item.theme} hover sx={{ cursor: 'pointer' }}
                onClick={() => navigate(`/events?theme=${encodeURIComponent(item.theme)}`)}
              >
                <TableCell>{item.theme}</TableCell>
                <TableCell>{item.total.toLocaleString()}</TableCell>
                <TableCell>{item.done.toLocaleString()}</TableCell>
                <TableCell>
                  <LinearProgress variant="determinate" value={item.percent} sx={{ mb: 0.5 }} />
                  <Typography variant="caption" color="text.secondary">{item.percent}%</Typography>
                </TableCell>
                <TableCell>
                  <Box sx={{ display: 'flex', gap: 0.5, flexWrap: 'wrap' }}>
                    {item.models.map((model) => (
                      <Chip key={model.model} size="small" variant="outlined" label={`${model.model} ×${model.count}`} />
                    ))}
                    {!item.models.length && <Typography variant="caption" color="text.secondary">—</Typography>}
                  </Box>
                </TableCell>
                <TableCell><Typography variant="caption">{item.last_generated || '—'}</Typography></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Paper>

      <Paper sx={{ overflowX: 'auto' }}>
        <Box sx={{ p: 2 }}><Typography variant="h5">按模型统计</Typography></Box>
        <Table size="small">
          <TableHead><TableRow>
            <TableCell>模型</TableCell><TableCell>摘要数</TableCell><TableCell>覆盖主题数</TableCell><TableCell>最近生成</TableCell><TableCell />
          </TableRow></TableHead>
          <TableBody>
            {data.models.map((item) => (
              <TableRow key={item.model}>
                <TableCell>{item.model}</TableCell>
                <TableCell>{item.count.toLocaleString()}</TableCell>
                <TableCell>{item.themes}</TableCell>
                <TableCell><Typography variant="caption">{item.last_generated || '—'}</Typography></TableCell>
                <TableCell>
                  <Button size="small" onClick={() => navigate(`/events?summary_model=${encodeURIComponent(item.model)}`)}>查看事件</Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Paper>

      <Paper sx={{ overflowX: 'auto' }}>
        <Box sx={{ p: 2 }}><Typography variant="h5">按 prompt profile 统计</Typography></Box>
        <Table size="small">
          <TableHead><TableRow>
            <TableCell>Profile</TableCell><TableCell>摘要数</TableCell><TableCell>最近生成</TableCell>
          </TableRow></TableHead>
          <TableBody>
            {(data.profiles || []).map((item) => (
              <TableRow key={item.profile}>
                <TableCell>{item.profile}</TableCell>
                <TableCell>{item.count.toLocaleString()}</TableCell>
                <TableCell><Typography variant="caption">{item.last_generated || '—'}</Typography></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Paper>

      <Paper sx={{ overflowX: 'auto' }}>
        <Box sx={{ p: 2 }}><Typography variant="h5">主题 × 模型矩阵</Typography></Box>
        <Table size="small">
          <TableHead><TableRow>
            <TableCell>主题</TableCell>
            {data.matrix.models.map((model) => <TableCell key={model}>{model}</TableCell>)}
          </TableRow></TableHead>
          <TableBody>
            {data.matrix.rows.map((row) => (
              <TableRow key={String(row.theme)}>
                <TableCell>{row.theme}</TableCell>
                {data.matrix.models.map((model) => (
                  <TableCell key={model}>{Number(row[model] || 0) || '—'}</TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Paper>
    </Box>
  )
}
