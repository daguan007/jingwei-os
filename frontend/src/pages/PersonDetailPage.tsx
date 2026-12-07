import { useEffect, useState, type ReactElement } from 'react'
import { Box, Button, Chip, Paper, Typography } from '@mui/material'
import { ArrowBack } from '@mui/icons-material'
import { useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import api from '../api/client'
import GuideNote from '../components/GuideNote'
import FeedbackEntry from '../components/FeedbackEntry'

interface PersonEvent {
  event_id: string
  canonical_title: string
  category: string
  start_date: string | null
  role: string
  role_tier: string
  evidence_quote: string
}

export default function PersonDetailPage({ modal = false }: { modal?: boolean }): ReactElement {
  const { id } = useParams()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const location = useLocation()
  const name = params.get('name') || id || ''
  const [items, setItems] = useState<PersonEvent[]>([])
  const [role, setRole] = useState('')

  useEffect(() => {
    api.get(`/api/v1/persons/${id}/events`, { params: role ? { role } : {} })
      .then((r) => setItems(r.data.data.items))
      .catch(() => setItems([]))
  }, [id, role])


  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      {!modal && (
        <>
          <Button startIcon={<ArrowBack />} size="small" onClick={() => navigate('/persons')} sx={{ justifySelf: 'start' }}>返回人物索引</Button>
          <FeedbackEntry
            targetType="person" targetId={String(id || '')} targetTitle={name}
            targetUrl={typeof window !== 'undefined' ? `${window.location.pathname}${window.location.search}` : ''}
          />
        </>
      )}
      <GuideNote title="人物事件时间线如何生成" items={[
        '人物身份来自两份教职工名册；部门与职务按不同时点保留，不假定当前值适用于历史记录。',
        '事件按人物角色关联，每条角色带证据原文与来源 URL；未归因证据在复核队列等待人工裁决。',
        '人物事件时间线只列可见事件；来源材料不可见时对应角色与证据不会展示。',
        '同名或部门变化会保留多个条目，不自动合并，避免误把同名者当作同一人。',
      ]} />
      <Paper sx={{ p: 3 }}>
        <Typography variant="h1">{name}</Typography>
        <Typography variant="body2" color="text.secondary">事件时间线与角色轨迹（{items.length} 条）</Typography>
      </Paper>
      <Paper sx={{ p: 2 }}>
        {items.map((item, index) => (
          <Box key={index} sx={{ py: 1.2, borderTop: '1px solid var(--jw-divider)' }}>
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
              <Button
                size="small"
                onClick={() => {
                  const background = (location.state as { background?: unknown } | null)?.background
                  navigate(`/events/${item.event_id}`, {
                    state: { background: background || location },
                  })
                }}
                sx={{ p: 0, minWidth: 0, textAlign: 'left', fontWeight: 550 }}
              >
                {item.canonical_title}
              </Button>
              <Chip size="small" label={item.role} />
              <Chip size="small" variant="outlined" label={item.role_tier} />
              <Typography variant="caption" color="text.secondary">{item.start_date || '—'}</Typography>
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
            <Typography variant="caption" color="text.secondary">{item.evidence_quote}</Typography>
          </Box>
        ))}
        {!items.length && <Typography variant="body2" color="text.secondary">暂无该人物的事件记录</Typography>}
      </Paper>
    </Box>
  )
}
