import { createTheme, type Theme } from '@mui/material/styles'

/** 可用阅读主题。新增主题只需在此追加一个 name + tokens + createTheme 分支。 */
export type ThemeName = 'dark' | 'light' | 'eyeCare' | 'paper'

/** 新用户首次访问时的默认阅读主题。 */
export const DEFAULT_THEME_NAME: ThemeName = 'eyeCare'

export interface ThemeTokens {
  appBg: string
  panelBg: string
  panelBorder: string
  inputBg: string
  textPrimary: string
  textSecondary: string
  divider: string
  linkColor: string
  scrollTrack: string
  scrollThumb: string
  scrollThumbHover: string
  articleText: string
  tableBorder: string
  codeBg: string
  noteBg: string
  noteBorder: string
  noteText: string
  noteTitle: string
  primary: string
  secondary: string
  bodyFont: string
  articleFont: string
  shadow: string
}

const SANS = '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif'
const SERIF = '"Songti SC", "Noto Serif SC", "Source Han Serif SC", "SimSun", Georgia, serif'

export const THEME_OPTIONS: {
  value: ThemeName
  label: string
  description: string
  swatch: string
  ink: string
}[] = [
  { value: 'dark', label: '深色', description: 'Linear 风格，低光环境', swatch: '#0b0c10', ink: '#e7e9f0' },
  { value: 'light', label: '明亮', description: '高对比白底，日常办公', swatch: '#ffffff', ink: '#1f2430' },
  { value: 'eyeCare', label: '护眼', description: '柔和豆沙绿，长时间阅读', swatch: '#e8efe4', ink: '#2f4034' },
  { value: 'paper', label: '类纸质', description: '米黄纸色 + 衬线字，展陈阅读', swatch: '#f5efe0', ink: '#3b3226' },
]

export const THEME_TOKENS: Record<ThemeName, ThemeTokens> = {
  dark: {
    appBg: '#0b0c10', panelBg: '#12141a', panelBorder: '#272b36', inputBg: '#171a22',
    textPrimary: '#e7e9f0', textSecondary: '#9ca3b4', divider: '#272b36',
    linkColor: '#8b95ff', scrollTrack: '#0b0c10', scrollThumb: '#272b36',
    scrollThumbHover: '#3a4050', articleText: '#d7dbe8', tableBorder: '#272b36',
    codeBg: '#171a22', noteBg: '#141b2e', noteBorder: '#40568c',
    noteText: '#b9c9e8', noteTitle: '#9db0ff',
    primary: '#8b95ff', secondary: '#55d6c2',
    bodyFont: SANS, articleFont: SANS, shadow: '0 8px 28px rgba(0,0,0,.35)',
  },
  light: {
    appBg: '#f5f6f9', panelBg: '#ffffff', panelBorder: '#e3e6ee', inputBg: '#ffffff',
    textPrimary: '#1f2430', textSecondary: '#697386', divider: '#e3e6ee',
    linkColor: '#4356d8', scrollTrack: '#f5f6f9', scrollThumb: '#c9cfdd',
    scrollThumbHover: '#aeb6c9', articleText: '#2b3242', tableBorder: '#dfe3ec',
    codeBg: '#f2f4f9', noteBg: '#eef2ff', noteBorder: '#b9c6f5',
    noteText: '#3b4a6b', noteTitle: '#3b4ec4',
    primary: '#4356d8', secondary: '#0d9488',
    bodyFont: SANS, articleFont: SANS, shadow: '0 6px 22px rgba(31,36,48,.08)',
  },
  eyeCare: {
    appBg: '#e8efe4', panelBg: '#f4f8f1', panelBorder: '#cfdcc8', inputBg: '#fbfdf9',
    textPrimary: '#26382b', textSecondary: '#5f7363', divider: '#cfdcc8',
    linkColor: '#2f6b4f', scrollTrack: '#e8efe4', scrollThumb: '#b9cdb4',
    scrollThumbHover: '#9ab894', articleText: '#2c3f30', tableBorder: '#cbd9c4',
    codeBg: '#eef4ea', noteBg: '#eaf3e2', noteBorder: '#b6cf9f',
    noteText: '#3d5a44', noteTitle: '#2e6b49',
    primary: '#3b7d5a', secondary: '#b07d2a',
    bodyFont: SANS, articleFont: SANS, shadow: '0 6px 22px rgba(38,56,43,.09)',
  },
  paper: {
    appBg: '#f0e9da', panelBg: '#fbf7ec', panelBorder: '#ded2b8', inputBg: '#fffdf6',
    textPrimary: '#3b3226', textSecondary: '#7a6c56', divider: '#ded2b8',
    linkColor: '#8a5a2b', scrollTrack: '#f0e9da', scrollThumb: '#d3c4a5',
    scrollThumbHover: '#b8a684', articleText: '#383025', tableBorder: '#d8c9ab',
    codeBg: '#f3ead7', noteBg: '#f6edd4', noteBorder: '#cdb68c',
    noteText: '#6a5537', noteTitle: '#8a5a2b',
    primary: '#8a6a3a', secondary: '#4f7a68',
    bodyFont: SANS, articleFont: SERIF, shadow: '0 4px 18px rgba(92,72,42,.12)',
  },
}

export function isThemeName(value: string | null): value is ThemeName {
  return value === 'dark' || value === 'light' || value === 'eyeCare' || value === 'paper'
}

export function createAppTheme(name: ThemeName): Theme {
  const t = THEME_TOKENS[name]
  const isDark = name === 'dark'
  const isPaper = name === 'paper'
  return createTheme({
    palette: {
      mode: isDark ? 'dark' : 'light',
      primary: { main: t.primary },
      secondary: { main: t.secondary },
      background: { default: t.appBg, paper: t.panelBg },
      text: { primary: t.textPrimary, secondary: t.textSecondary },
      divider: t.divider,
    },
    shape: { borderRadius: isPaper ? 6 : 10 },
    typography: {
      fontFamily: t.bodyFont,
      fontSize: isPaper ? 14.5 : 14,
      h1: { fontSize: 25, fontWeight: 650, letterSpacing: isPaper ? 0.4 : 0 },
      h2: { fontSize: 18, fontWeight: 650 },
      h5: { fontSize: 16, fontWeight: 650 },
      button: { textTransform: 'none' },
    },
    components: {
      MuiCssBaseline: {
        styleOverrides: {
          'html, body': { background: t.appBg, colorScheme: isDark ? 'dark' : 'light' },
          body: { background: t.appBg },
        },
      },
      MuiAppBar: {
        styleOverrides: {
          root: {
            backgroundColor: t.panelBg,
            borderBottom: `1px solid ${t.panelBorder}`,
            color: t.textPrimary,
            boxShadow: 'none',
          },
        },
      },
      MuiPaper: {
        styleOverrides: {
          root: {
            backgroundImage: 'none',
            border: `1px solid ${t.panelBorder}`,
            boxShadow: t.shadow,
          },
        },
      },
      MuiOutlinedInput: {
        styleOverrides: {
          root: { background: t.inputBg, fontSize: 13.5 },
          notchedOutline: { borderColor: t.panelBorder },
        },
      },
      MuiTableCell: {
        styleOverrides: { root: { borderColor: t.divider } },
      },
      MuiChip: { styleOverrides: { root: { fontSize: 12 } } },
      MuiButton: { styleOverrides: { root: { fontWeight: 550 } } },
    },
  })
}

/** 把 tokens 写入 CSS 变量，供 styles.css / ECharts 共用，保持单一事实来源。 */
export function applyThemeVariables(name: ThemeName): void {
  const root = document.documentElement
  root.dataset.theme = name
  Object.entries(THEME_TOKENS[name]).forEach(([key, value]) => {
    const cssVar = `--jw-${key.replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`)}`
    root.style.setProperty(cssVar, value)
  })
}
