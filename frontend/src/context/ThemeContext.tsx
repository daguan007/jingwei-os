import {
  createContext, useCallback, useContext, useEffect, useMemo, useState,
  type ReactNode,
} from 'react'
import { ThemeProvider as MuiThemeProvider } from '@mui/material/styles'
import {
  applyThemeVariables, createAppTheme, DEFAULT_THEME_NAME, isThemeName,
  THEME_TOKENS, type ThemeName, type ThemeTokens,
} from '../theme'

const STORAGE_KEY = 'jingwei_theme'

interface ThemeContextValue {
  themeName: ThemeName
  setThemeName: (name: ThemeName) => void
  tokens: ThemeTokens
}

const ThemeContext = createContext<ThemeContextValue | null>(null)

function readInitialTheme(): ThemeName {
  const saved = localStorage.getItem(STORAGE_KEY)
  return isThemeName(saved) ? saved : DEFAULT_THEME_NAME
}

export function AppThemeProvider({ children }: { children: ReactNode }) {
  const [themeName, setThemeNameState] = useState<ThemeName>(readInitialTheme)
  const theme = useMemo(() => createAppTheme(themeName), [themeName])

  const setThemeName = useCallback((name: ThemeName) => {
    localStorage.setItem(STORAGE_KEY, name)
    setThemeNameState(name)
  }, [])

  useEffect(() => {
    applyThemeVariables(themeName)
  }, [themeName])

  const value = useMemo<ThemeContextValue>(
    () => ({ themeName, setThemeName, tokens: THEME_TOKENS[themeName] }),
    [themeName, setThemeName],
  )

  return (
    <ThemeContext.Provider value={value}>
      <MuiThemeProvider theme={theme}>{children}</MuiThemeProvider>
    </ThemeContext.Provider>
  )
}

export function useAppTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext)
  if (!ctx) throw new Error('useAppTheme 必须在 AppThemeProvider 内使用')
  return ctx
}
