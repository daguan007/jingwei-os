import { useState, type MouseEvent, type ReactElement } from 'react'
import {
  Box, IconButton, ListItemText, Menu, MenuItem, Tooltip, Typography,
} from '@mui/material'
import { PaletteOutlined, Check } from '@mui/icons-material'
import { THEME_OPTIONS } from '../theme'
import { useAppTheme } from '../context/ThemeContext'

export default function ThemeSwitcher(): ReactElement {
  const { themeName, setThemeName } = useAppTheme()
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)

  const open = (event: MouseEvent<HTMLElement>) => setAnchor(event.currentTarget)
  const close = () => setAnchor(null)

  return (
    <>
      <Tooltip title="阅读主题">
        <IconButton size="small" onClick={open} aria-label="切换阅读主题">
          <PaletteOutlined fontSize="small" />
        </IconButton>
      </Tooltip>
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={close} PaperProps={{ sx: { minWidth: 236 } }}>
        <Box sx={{ px: 2, py: 1 }}>
          <Typography variant="caption" color="text.secondary">阅读主题 · 自动保存</Typography>
        </Box>
        {THEME_OPTIONS.map((option) => (
          <MenuItem
            key={option.value}
            selected={option.value === themeName}
            onClick={() => { setThemeName(option.value); close() }}
            sx={{ gap: 1.5, py: 1 }}
          >
            <Box
              sx={{
                width: 26, height: 26, borderRadius: '6px', flexShrink: 0,
                bgcolor: option.swatch, color: option.ink,
                border: '1px solid', borderColor: 'divider',
                display: 'grid', placeItems: 'center', fontSize: 12,
              }}
            >
              {option.value === themeName ? <Check sx={{ fontSize: 15 }} /> : 'Aa'}
            </Box>
            <ListItemText
              primary={option.label}
              secondary={option.description}
              primaryTypographyProps={{ fontSize: 13.5 }}
              secondaryTypographyProps={{ fontSize: 11.5 }}
            />
          </MenuItem>
        ))}
      </Menu>
    </>
  )
}
