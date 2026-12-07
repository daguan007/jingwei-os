import { useEffect, useState, type ReactElement } from 'react'
import {
  Box, Button, Chip, Grid, Paper, TextField, Typography,
} from '@mui/material'
import { useLocation, useNavigate } from 'react-router-dom'
import api from '../api/client'
import GuideNote from '../components/GuideNote'

interface Person {
  person_id: string
  canonical_name: string
  org: string
  person_type: string | null
  needs_disambiguation: number
  event_count?: number
}

export default function PersonsPage(): ReactElement {
  const navigate = useNavigate()
  const location = useLocation()
  const [items, setItems] = useState<Person[]>([])
  const [keyword, setKeyword] = useState('')
  const [org, setOrg] = useState('')

  const load = async () => {
    const params: Record<string, string | number> = { limit: 200 }
    if (keyword) params.keyword = keyword
    if (org) params.org = org
    const response = await api.get('/api/v1/persons', { params })
    setItems(response.data.data.items)
  }

  useEffect(() => { void load() }, [])

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2 }}>
        <Typography variant="h1">人物索引</Typography>
      </Box>
      <GuideNote title="人物从何而来" items={[
        '人物由两份教职工名册与正文共同识别：名册提供姓名、部门与别名，正文提供角色语境。',
        '只有“名册命中 + 显式姓名句式”才自动生成人物角色边；宽正则命中进入复核队列，需人工确认后才写回。',
        '人物可见性由关联事件派生：只出现在不可见事件中的人物不进入索引。',
        '同名或部门变更会保留多个名册条目，详情页按事件时间线展示角色与证据来源。',
      ]} />
      <Paper sx={{ p: 2 }}>
        <Grid container spacing={1.5} alignItems="center">
          <Grid item xs={12} md={4}>
            <TextField label="姓名" value={keyword} onChange={(e) => setKeyword(e.target.value)} fullWidth size="small" />
          </Grid>
          <Grid item xs={12} md={4}>
            <TextField label="部门" value={org} onChange={(e) => setOrg(e.target.value)} fullWidth size="small" />
          </Grid>
          <Grid item xs={12} md={2}>
            <Button variant="contained" fullWidth onClick={() => void load()}>筛选</Button>
          </Grid>
        </Grid>
      </Paper>
      <Paper>
        {items.map((person) => (
          <Box key={person.person_id} onClick={() => navigate(`/persons/${person.person_id}?name=${encodeURIComponent(person.canonical_name)}`, { state: { background: location } })} sx={{ display: 'flex', alignItems: 'center', gap: 2, px: 2, py: 1.2, borderBottom: '1px solid var(--jw-divider)', cursor: 'pointer', '&:hover': { bgcolor: 'action.hover' } }}>
            <Typography variant="body2" sx={{ minWidth: 100 }}>{person.canonical_name}</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ flexGrow: 1 }}>{person.org || '—'}</Typography>
            <Chip size="small" variant="outlined" label={`${person.event_count ?? 0} 个关联事件`} />
            {person.needs_disambiguation ? <Chip size="small" color="warning" label="待消歧" /> : null}
          </Box>
        ))}
        {!items.length && <Typography sx={{ p: 2 }} variant="body2" color="text.secondary">暂无人物数据</Typography>}
      </Paper>
    </Box>
  )
}
