import type { ReactElement } from 'react'
import {
  Box, Button, Chip, Paper, Typography,
} from '@mui/material'
import { CheckCircleOutline } from '@mui/icons-material'
import { DEFAULT_THEME_NAME, THEME_OPTIONS, THEME_TOKENS } from '../theme'
import { useAppTheme } from '../context/ThemeContext'
import GuideNote from '../components/GuideNote'
import AdminSubNav from '../components/AdminSubNav'

export default function AppearancePage(): ReactElement {
  const { themeName, setThemeName, tokens } = useAppTheme()

  return (
    <Box sx={{ display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', alignItems: 'baseline', gap: 2 }}>
        <Typography variant="h1">外观设置</Typography>
        <Typography variant="body2" color="text.secondary">
          阅读主题保存在本机浏览器，切换后立即生效，不影响归档数据
        </Typography>
      </Box>
      <AdminSubNav />
      <GuideNote items={[
        '四种阅读主题 dark / light / eyeCare / paper；新用户默认护眼，设置保存在本机浏览器，不影响其他账号与归档数据。',
        '侧栏支持折叠与拖拽排序；详情弹窗可全屏查看，关闭后返回原列表并保持筛选与滚动位置。',
        '各管理页的「使用与逻辑说明」默认收起，点击标题即可展开；配色随阅读主题自动调整。',
      ]} />

      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr', lg: 'repeat(4, 1fr)' }, gap: 2 }}>
        {THEME_OPTIONS.map((option) => {
          const t = THEME_TOKENS[option.value]
          const active = option.value === themeName
          return (
            <Paper
              key={option.value}
              sx={{
                p: 0, overflow: 'hidden', cursor: 'pointer',
                borderColor: active ? 'primary.main' : 'divider',
                borderWidth: active ? 2 : 1,
                transition: 'transform .15s ease',
                '&:hover': { transform: 'translateY(-2px)' },
              }}
              onClick={() => setThemeName(option.value)}
            >
              <Box sx={{ p: 2, bgcolor: t.appBg, borderBottom: `1px solid ${t.panelBorder}` }}>
                <Box sx={{ p: 1.5, bgcolor: t.panelBg, border: `1px solid ${t.panelBorder}`, borderRadius: 1 }}>
                  <Typography sx={{ color: t.textPrimary, fontFamily: t.bodyFont, fontSize: 13, fontWeight: 650 }}>
                    校史资料标题示例
                  </Typography>
                  <Typography sx={{ color: t.articleText, fontFamily: t.articleFont, fontSize: 11.5, mt: 0.8, lineHeight: 1.8 }}>
                    一九七六年至今，学校在职业教育发展脉络中不断演进……
                  </Typography>
                  <Box sx={{ display: 'flex', gap: 0.8, mt: 1.2 }}>
                    <Box sx={{ width: 28, height: 6, borderRadius: 3, bgcolor: t.primary }} />
                    <Box sx={{ width: 18, height: 6, borderRadius: 3, bgcolor: t.secondary }} />
                  </Box>
                </Box>
              </Box>
              <Box sx={{ p: 1.6, display: 'flex', alignItems: 'center', gap: 1 }}>
                <Box sx={{ width: 20, height: 20, borderRadius: '50%', bgcolor: option.swatch, border: '1px solid', borderColor: 'divider' }} />
                <Typography variant="body2" sx={{ fontWeight: 600, flexGrow: 1 }}>{option.label}</Typography>
                {active && <Chip size="small" color="primary" icon={<CheckCircleOutline />} label="当前" />}
              </Box>
              <Typography variant="caption" color="text.secondary" sx={{ px: 1.6, pb: 1.6, display: 'block' }}>
                {option.description}
              </Typography>
            </Paper>
          )
        })}
      </Box>

      <Paper sx={{ p: 3, bgcolor: tokens.panelBg }}>
        <Typography variant="h5" gutterBottom>正文阅读预览</Typography>
        <Box className="article-body" sx={{ mt: 1 }}>
          <Typography component="h3" sx={{ fontFamily: 'inherit', fontSize: 17, fontWeight: 650, mb: 1 }}>
            关于校史资料整理工作的说明
          </Typography>
          <p>
            校史资料以五个归档主题库为原始依据，涵盖校务公告、校园文化、校园信息、校务公开与旧系统校园信息。
            系统在保留原始归档只读的前提下，另行构建事件衍生库，用于记录规范事件、人物角色与时间轴。
          </p>
          <p>
            阅读主题仅影响界面呈现，不改变任何资料内容。类纸质主题采用米黄底色与衬线字体，适合长时间阅读与展陈讲解；
            护眼主题采用柔和豆沙绿，适合日常办公；深色与明亮主题分别适配低光与高对比环境。
          </p>
          <table>
            <tbody>
              <tr><th>项目</th><th>说明</th></tr>
              <tr><td>数据原则</td><td>归档只读、证据优先、增量可逆</td></tr>
              <tr><td>主题偏好</td><td>保存在 localStorage，跨设备不同步</td></tr>
            </tbody>
          </table>
        </Box>
      </Paper>

      <Box sx={{ display: 'flex', gap: 1.5, alignItems: 'center' }}>
        <Button variant="outlined" onClick={() => setThemeName(DEFAULT_THEME_NAME)}>恢复默认护眼</Button>
        <Typography variant="caption" color="text.secondary">当前主题：{THEME_OPTIONS.find((o) => o.value === themeName)?.label}</Typography>
      </Box>
    </Box>
  )
}
