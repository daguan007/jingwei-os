import { useEffect, useRef, useState, type ReactElement } from 'react'
import echarts, { type EChartsType } from '../echarts'
import {
  Box, Button, Chip, MenuItem, Paper, Select, TextField, Typography,
} from '@mui/material'
import api from '../api/client'
import GuideNote from '../components/GuideNote'
import RelationRuleDialog from '../components/RelationRuleDialog'
import { useAppTheme } from '../context/ThemeContext'
import { useSearchParams } from 'react-router-dom'

interface GraphNode { id: string; type: string; label: string; category?: string }
interface GraphEdge {
  source: string; target: string; type: string; label: string
  confidence: number; evidence_quote: string; source_url: string
}
interface GraphData {
  nodes: GraphNode[]
  edges: GraphEdge[]
  truncated: boolean
}

export default function GraphPage(): ReactElement {
  const { tokens } = useAppTheme()
  const [params] = useSearchParams()
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<EChartsType | null>(null)
  const [center, setCenter] = useState(() => params.get('center') || '')
  const [type, setType] = useState(() => (
    params.get('type') === 'person' ? 'person' : 'event'
  ))
  const [depth, setDepth] = useState(() => (
    Number(params.get('depth')) === 2 ? 2 : 1
  ))
  const [data, setData] = useState<GraphData | null>(null)
  const [selected, setSelected] = useState<GraphEdge | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (containerRef.current && !chartRef.current) {
      chartRef.current = echarts.init(containerRef.current, undefined, { renderer: 'canvas' })
    }
    return () => {
      chartRef.current?.off('click')
      chartRef.current?.dispose()
      chartRef.current = null
    }
  }, [])

  useEffect(() => {
    if (!chartRef.current || !data) return
    const labels = new Map(data.nodes.map((node) => [node.id, node.label]))
    chartRef.current.setOption({
      backgroundColor: 'transparent',
      tooltip: {
          backgroundColor: tokens.panelBg, borderColor: tokens.panelBorder,
          textStyle: { color: tokens.textPrimary },
        formatter: (params: { dataType: string; data: { name?: string; label?: string; type?: string; confidence?: number } }) => {
          if (params.dataType === 'edge') {
            return `${params.data.type || ''} · ${params.data.confidence?.toFixed(2) || ''}`
          }
          return params.data.label || params.data.name || ''
        },
      },
      series: [
        {
          type: 'graph',
          layout: 'force',
          roam: true,
          draggable: true,
          force: { repulsion: 320, edgeLength: 130 },
          label: { show: true, color: tokens.textPrimary, fontSize: 11, overflow: 'truncate', width: 150 },
          lineStyle: { color: tokens.divider, width: 1.2, curveness: 0.12 },
          itemStyle: { borderColor: tokens.appBg, borderWidth: 1 },
          data: data.nodes.map((node) => ({
            id: node.id,
            name: node.label,
            label: { formatter: node.label },
            symbolSize: node.type === 'event' ? 22 : 14,
            itemStyle: { color: node.type === 'event' ? tokens.primary : tokens.secondary },
          })),
          links: data.edges.map((edge) => ({
            source: edge.source,
            target: edge.target,
            name: edge.label,
            type: edge.type,
            confidence: edge.confidence,
          })),
          emphasis: { focus: 'adjacency' },
        },
      ],
    })
    chartRef.current.off('click')
    chartRef.current.on('click', (params: { dataType?: string; dataIndex?: number }) => {
      if (params.dataType === 'edge' && params.dataIndex !== undefined) {
        setSelected(data.edges[params.dataIndex] || null)
      }
    })
    void labels
  }, [data, tokens])

  const load = async () => {
    if (!center.trim()) return
    setError('')
    try {
      const response = await api.get('/api/v1/graph', {
        params: { center: center.trim(), type, depth, limit: 200 },
      })
      setData(response.data.data)
      setSelected(null)
    } catch {
      setError('子图加载失败，请检查中心节点 ID')
    }
  }

  // 从事件/人物页面带 center 参数进入时自动展开子图
  useEffect(() => {
    if (params.get('center')) void load()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, flexWrap: 'wrap' }}>
        <Typography variant="h1">关系图</Typography>
        <Typography variant="body2" color="text.secondary">中心节点 + 局部展开，图谱为辅助视图</Typography>
        <Box sx={{ ml: 'auto' }}><RelationRuleDialog /></Box>
      </Box>
      <GuideNote title="图谱只是辅助视图" items={[
        '节点来自事件、人物与名册；边来自人物角色、同系列、标题相似等关系，均保留原文证据与来源链接。',
        '为避免全量渲染，图谱只展开中心节点 1—2 层并限制节点数量；每条边可回到原文核对。',
        '图谱只显示由可见材料派生的节点与边；关系需两端事件可见且证据来源可见。',
        '不确定的人物关系先进入复核队列，未经确认不会成为正式边。',
      ]} />
      <Paper sx={{ p: 2 }}>
        <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
          <TextField label="中心节点 ID" value={center} onChange={(e) => setCenter(e.target.value)} size="small" sx={{ minWidth: 260 }} />
          <Select value={type} onChange={(e) => setType(e.target.value)} size="small">
            <MenuItem value="event">事件</MenuItem>
            <MenuItem value="person">人物</MenuItem>
          </Select>
          <Select value={depth} onChange={(e) => setDepth(Number(e.target.value))} size="small">
            <MenuItem value={1}>深度 1</MenuItem>
            <MenuItem value={2}>深度 2</MenuItem>
          </Select>
          <Button variant="contained" onClick={() => void load()}>展开</Button>
          {data && <Chip size="small" label={`${data.nodes.length} 节点 / ${data.edges.length} 边${data.truncated ? '（已截断）' : ''}`} />}
        </Box>
      </Paper>
      {error && <Typography color="error" variant="body2">{error}</Typography>}
      <Paper sx={{ height: 560, position: 'relative', overflow: 'hidden' }}>
        <div ref={containerRef} style={{ width: '100%', height: '100%' }} />
        {!data && (
          <Typography variant="body2" color="text.secondary" sx={{ position: 'absolute', top: 20, left: 20 }}>
            输入事件或人物 ID 后展开局部子图
          </Typography>
        )}
      </Paper>
      {selected && (
        <Paper sx={{ p: 2 }}>
          <Typography variant="body2" sx={{ fontWeight: 600 }}>
            {selected.type} · {selected.label} · 置信度 {selected.confidence?.toFixed(2)}
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>{selected.evidence_quote}</Typography>
          {selected.source_url && (
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', overflowWrap: 'anywhere', wordBreak: 'break-all' }}>{selected.source_url}</Typography>
          )}
        </Paper>
      )}
    </Box>
  )
}
