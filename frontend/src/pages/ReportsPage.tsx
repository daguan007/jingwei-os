import { useEffect, useState, type ReactElement } from 'react'
import { Box, Chip, Paper, Typography } from '@mui/material'
import { useNavigate } from 'react-router-dom'
import api from '../api/client'

interface ReportItem {
  slug: string
  title: string
  summary: string
  category: string
  source_dir: string
  enabled: number
  sort_order: number
  updated_at: string
}

export default function ReportsPage(): ReactElement {
  const [items, setItems] = useState<ReportItem[]>([])
  const [error, setError] = useState('')
  const navigate = useNavigate()

  useEffect(() => {
    api.get('/api/v1/reports')
      .then((response) => setItems(response.data.data.items))
      .catch(() => setError('研究报告列表加载失败'))
  }, [])

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2 }}>
        <Typography variant="h1">研究报告</Typography>
        <Typography variant="body2" color="text.secondary">
          基于归档资料的研究过程与结论 · 引用可回链原文
        </Typography>
      </Box>
      {error && <Typography color="error" variant="body2">{error}</Typography>}

      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, gap: 2 }}>
        {items.map((item) => (
          <Paper
            key={item.slug}
            sx={{ p: 2.5, cursor: 'pointer', '&:hover': { borderColor: 'primary.main' } }}
            onClick={() => navigate(`/reports/${item.slug}`)}
          >
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1 }}>
              <Chip size="small" label={item.category || item.source_dir} />
              <Typography variant="caption" color="text.secondary">
                {item.updated_at ? item.updated_at.replace('T', ' ') : '—'}
              </Typography>
            </Box>
            <Typography variant="h5" gutterBottom>{item.title}</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ lineHeight: 1.8 }}>
              {item.summary || '暂无摘要'}
            </Typography>
          </Paper>
        ))}
        {!items.length && !error && (
          <Paper sx={{ p: 3, gridColumn: '1 / -1' }}>
            <Typography variant="body2" color="text.secondary">
              暂无已注册的研究报告。管理员可在研究目录中放置 Markdown 文件后执行刷新。
            </Typography>
          </Paper>
        )}
      </Box>
    </Box>
  )
}
