import { useEffect, useState, type ReactElement } from 'react'
import { Alert, Box, Button, Chip, Paper, Typography } from '@mui/material'
import { ArrowBack, MenuBookOutlined } from '@mui/icons-material'
import { useNavigate, useParams } from 'react-router-dom'
import api from '../api/client'
import GuideNote from '../components/GuideNote'

interface ReportItem {
  slug: string
  title: string
  summary: string
  category: string
  category_slug: string
  visibility: string
  sort_order: number
  updated_at: string
}

interface CategoryInfo {
  slug: string
  name: string
  description: string
  visibility: string
}

export default function ResearchCategoryPage(): ReactElement {
  const { slug } = useParams()
  const navigate = useNavigate()
  const [category, setCategory] = useState<CategoryInfo | null>(null)
  const [items, setItems] = useState<ReportItem[]>([])
  const [error, setError] = useState('')

  useEffect(() => {
    api.get(`/api/v1/research/categories/${slug}/reports`)
      .then((response) => {
        setCategory(response.data.data.category)
        setItems(response.data.data.items)
      })
      .catch(() => setError('研究分类加载失败'))
  }, [slug])

  if (error) return <Alert severity="error">{error}</Alert>
  if (!category) return <Typography>加载中…</Typography>

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Button startIcon={<ArrowBack />} size="small" sx={{ justifySelf: 'start' }} onClick={() => navigate('/reports')}>
        返回研究报告
      </Button>

      <Paper sx={{ p: 3 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 1 }}>
          <MenuBookOutlined color="primary" />
          <Typography variant="h1">{category.name}</Typography>
          <Chip size="small" label={`${items.length} 篇`} />
        </Box>
        {category.description && (
          <Typography variant="body2" color="text.secondary">{category.description}</Typography>
        )}
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
          本分类呈现研究过程与结论；报告中的引用可回链到原始归档资料。
        </Typography>
      </Paper>

      <GuideNote title="研究报告与原始档案的关系" items={[
        '研究报告是研究过程与结论的呈现，与档案检索中的客观记录分开存放。',
        '报告以 Markdown 为源，已注册的研究目录会自动生成分类导航；新增文件后刷新即可出现。',
        '编号引用（如 [A1]）指向来源索引，能匹配归档原文的会回链到文档详情，外部政策保留原链接。',
      ]} />
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: '1fr 1fr' }, gap: 2 }}>
        {items.map((item) => (
          <Paper
            key={item.slug}
            sx={{ p: 2.5, cursor: 'pointer', '&:hover': { borderColor: 'primary.main' } }}
            onClick={() => navigate(`/reports/${item.slug}`)}
          >
            <Box sx={{ display: 'flex', gap: 1, alignItems: 'center', mb: 1 }}>
              <Chip size="small" variant="outlined" label={item.visibility} />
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
        {!items.length && (
          <Paper sx={{ p: 3, gridColumn: '1 / -1' }}>
            <Typography variant="body2" color="text.secondary">本分类暂无可见的研究报告。</Typography>
          </Paper>
        )}
      </Box>
    </Box>
  )
}
