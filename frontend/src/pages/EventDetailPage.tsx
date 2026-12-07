import { useEffect, useState, type ReactElement } from 'react'
import { Alert, Box, Button, Chip, Paper, Typography } from '@mui/material'
import { ArrowBack } from '@mui/icons-material'
import { useLocation, useNavigate, useParams } from 'react-router-dom'
import api from '../api/client'
import GuideNote from '../components/GuideNote'
import FeedbackEntry from '../components/FeedbackEntry'
import DocumentDrawer from '../components/DocumentDrawer'
import RelationRuleDialog from '../components/RelationRuleDialog'

interface EventDetail {
  event_id: string
  canonical_title: string
  category: string
  series_id: string | null
  start_date: string | null
  end_date: string | null
  date_precision: string
  date_basis: string
  summary: string
  summary_llm?: string
  summary_model?: string
  summary_at?: string
  summary_status?: string
  importance: string
  source_count: number
  occurrences: { theme: string; article_id: number; article_title?: string; source_url?: string; publish_time?: string; evidence_quote: string; confidence: number; evidence_tier?: string | null }[]
  participants: { canonical_name: string; role: string; role_tier: string; evidence_quote: string; confidence: number }[]
  relations: { to_event: string; from_event: string; relation_type: string; confidence: number; other_event_id?: string; other_event_title?: string }[]
}

export default function EventDetailPage({ modal = false }: { modal?: boolean }): ReactElement {
  const { id } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const [drawer, setDrawer] = useState<{ theme: string; articleId: number } | null>(null)
  const [event, setEvent] = useState<EventDetail | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.get(`/api/v1/events/${id}`).then((r) => setEvent(r.data.data)).catch(() => setError('事件不存在'))
  }, [id])

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      {!modal && (
        <>
          <Button startIcon={<ArrowBack />} size="small" onClick={() => navigate('/events')} sx={{ justifySelf: 'start' }}>返回时间轴</Button>
          {event && (
            <FeedbackEntry
              targetType="event" targetId={event.event_id} targetTitle={event.canonical_title}
              targetUrl={typeof window !== 'undefined' ? `${window.location.pathname}${window.location.search}` : ''}
            />
          )}
        </>
      )}
      {error && <Alert severity="error">{error}</Alert>}
      {event && (
        <>
          <GuideNote dense title="事件与双时间轴" items={[
            'start_date 是事件实际发生期，优先取正文首句/落款；publish_time 是文档发布时间，两者不可混用。',
            'date_precision 与 date_basis 标明日期精度与依据；多个候选日期保存在 date_candidates。',
            '来源文档、人物角色、关联事件均按证据链接；模型摘要为草稿，标注模型名与生成时间。',
            '来源文档列表按当前账号可见性过滤；主题不可见时，即使单条材料设为可见也不会显示。',
            '“图谱ID”是稳定事件 ID，可作为关系图谱的中心节点；关联事件的 ID 同样可直接展开其局部子图。',
          ]} />
          <Paper sx={{ p: 3 }}>
            <Typography variant="h1" gutterBottom>{event.canonical_title}</Typography>
            <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
              <Chip size="small" label={event.category} />
              <Chip size="small" variant="outlined" label={`发生：${event.start_date || '—'}（${event.date_precision} / ${event.date_basis}）`} />
              {event.end_date && <Chip size="small" variant="outlined" label={`至：${event.end_date}`} />}
              <Chip size="small" variant="outlined" label={`重要性：${event.importance}`} />
              <Chip size="small" variant="outlined" label={`来源：${event.source_count}`} />
              <Button
                size="small"
                sx={{ p: 0, minWidth: 0, fontFamily: 'monospace', fontSize: 11 }}
                onClick={() => navigate(`/graph?center=${encodeURIComponent(event.event_id)}&type=event`)}
              >
                图谱ID {event.event_id.slice(0, 12)}…
              </Button>
            </Box>
            <Typography variant="body2" color="text.secondary" mt={2}>{event.summary}</Typography>
          </Paper>

          {event.summary_llm && (
            <Paper sx={{ p: 3 }}>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.5, flexWrap: 'wrap' }}>
                <Typography variant="h5">模型摘要</Typography>
                <Chip size="small" color="primary" label={event.summary_status === 'accepted' ? '已采用' : '草稿'} />
                {event.summary_model && <Chip size="small" variant="outlined" label={event.summary_model} />}
                {event.summary_at && <Typography variant="caption" color="text.secondary">生成于 {event.summary_at.replace('T', ' ')}</Typography>}
              </Box>
              <Typography variant="body2">{event.summary_llm}</Typography>
            </Paper>
          )}

          <Paper sx={{ p: 3 }}>
            <Typography variant="h5" gutterBottom>人物与角色（{event.participants.length}）</Typography>
            {event.participants.map((person, index) => (
              <Box key={index} sx={{ py: 1, borderTop: '1px solid var(--jw-divider)' }}>
                <Typography variant="body2">
                  {person.canonical_name} · {person.role} <Typography component="span" variant="caption" color="text.secondary">（{person.role_tier} / {person.confidence?.toFixed(2)}）</Typography>
                </Typography>
                <Typography variant="caption" color="text.secondary">{person.evidence_quote}</Typography>
              </Box>
            ))}
            {!event.participants.length && <Typography variant="body2" color="text.secondary">暂无高置信人物证据</Typography>}
          </Paper>

          <Paper sx={{ p: 3 }}>
            <Typography variant="h5" gutterBottom>原文档（用于提取事件的原文）（{event.occurrences.length}）</Typography>
            {event.occurrences.map((item, index) => (
              <Box key={index} sx={{ py: 1, borderTop: '1px solid var(--jw-divider)' }}>
                <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap' }}>
                  <Button
                    size="small"
                    onClick={() => setDrawer({ theme: item.theme, articleId: item.article_id })}
                    sx={{ p: 0, minWidth: 0, textAlign: 'left' }}
                  >
                    {item.article_title || `${item.theme} · #${item.article_id}`}
                  </Button>
                  <Chip size="small" variant="outlined" label={item.theme} />
                  {item.evidence_tier && <Chip size="small" color="primary" variant="outlined" label={`证据级 ${item.evidence_tier}`} />}
                  <Typography variant="caption" color="text.secondary">#{item.article_id}</Typography>
                </Box>
                <Typography variant="caption" color="text.secondary">{item.evidence_quote}</Typography>
              </Box>
            ))}
          </Paper>

          {!!event.relations.length && (
            <Paper sx={{ p: 3 }}>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap', mb: 1 }}>
                <Typography variant="h5">关联事件</Typography>
                <RelationRuleDialog label="这些关联如何建立？" />
              </Box>
              {event.relations.map((item, index) => (
                <Box key={index} sx={{ py: 0.6, display: 'flex', gap: 1, alignItems: 'center', flexWrap: 'wrap', borderTop: '1px solid var(--jw-divider)' }}>
                  <Chip size="small" label={item.relation_type} />
                  <Button
                    size="small"
                    onClick={() => {
                      const target = item.other_event_id || (item.from_event === event.event_id ? item.to_event : item.from_event)
                      const background = (location.state as { background?: unknown } | null)?.background
                      navigate(`/events/${target}`, {
                        state: { background: background || location },
                      })
                    }}
                    sx={{ p: 0, minWidth: 0, textAlign: 'left' }}
                  >
                    {item.other_event_title || (item.from_event === event.event_id ? item.to_event : item.from_event)}
                  </Button>
                  <Typography variant="caption" color="text.secondary">置信度 {item.confidence?.toFixed(2)}</Typography>
                  <Button
                    size="small"
                    sx={{ p: 0, minWidth: 0, fontFamily: 'monospace', fontSize: 11 }}
                    onClick={() => {
                      const target = item.other_event_id || (item.from_event === event.event_id ? item.to_event : item.from_event)
                      navigate(`/graph?center=${encodeURIComponent(target)}&type=event`)
                    }}
                  >
                    图谱ID {(item.other_event_id || '').slice(0, 10)}…
                  </Button>
                </Box>
              ))}
            </Paper>
          )}
        </>
      )}
      <DocumentDrawer
        open={Boolean(drawer)}
        theme={drawer?.theme || ''}
        articleId={drawer?.articleId || null}
        eyebrow="原文档 · 用于提取事件的原文"
        onClose={() => setDrawer(null)}
      />
    </Box>
  )
}
