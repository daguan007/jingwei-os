import { useState, type CSSProperties, type FormEvent, type ReactElement } from 'react'
import { Alert, Box } from '@mui/material'
import { useDispatch } from 'react-redux'
import { useNavigate } from 'react-router-dom'
import api from '../api/client'
import { describeApiError } from '../utils/apiError'
import { setIdentity } from '../store/authSlice'
import { useFeatures } from '../context/FeaturesContext'
import { useAppTheme } from '../context/ThemeContext'
import LoginStarfield from '../components/LoginStarfield'
import ThemeSwitcher from '../components/ThemeSwitcher'

const REMEMBER_KEY = 'jingwei_remember_user'
const DEFAULT_USERNAME = 'feedback'

export default function LoginPage(): ReactElement {
  const [username, setUsername] = useState(
    () => localStorage.getItem(REMEMBER_KEY) || DEFAULT_USERNAME,
  )
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [remember, setRemember] = useState(
    () => Boolean(localStorage.getItem(REMEMBER_KEY)),
  )
  const [error, setError] = useState('')
  const [hint, setHint] = useState('')
  const [busy, setBusy] = useState(false)
  const dispatch = useDispatch()
  const navigate = useNavigate()
  const { features } = useFeatures()
  const { themeName, tokens } = useAppTheme()

  const publicPath = features.find((f) => f.path && f.public)?.path
  const isDark = themeName === 'dark'

  // 参考版式的金色玻璃拟态：深色用透亮玻璃，浅色用不透光纸面玻璃
  const cssVars = {
    '--login-card-bg': isDark ? 'rgba(255,255,255,0.045)' : 'rgba(255,255,255,0.86)',
    '--login-card-border': isDark ? 'rgba(212,168,83,0.22)' : 'rgba(138,106,58,0.30)',
    '--login-brand': isDark ? '#e8dcc8' : '#6b4f24',
    '--login-subtitle': isDark ? '#8b98ad' : '#6b7280',
    '--login-label': isDark ? '#aab6c8' : '#4b5563',
    '--login-field-bg': isDark ? 'rgba(255,255,255,0.04)' : 'rgba(255,255,255,0.72)',
    '--login-field-border': isDark ? 'rgba(255,255,255,0.12)' : 'rgba(90,70,40,0.25)',
    '--login-text': isDark ? '#e6edf7' : '#3b3226',
    '--login-placeholder': isDark ? '#5d6a80' : '#9a8f7c',
    '--login-gold': isDark ? '#d4a853' : '#8a5a2b',
    '--login-gold-light': isDark ? '#e8dcc8' : '#c39b5e',
    '--login-glow': isDark ? 'rgba(212,168,83,0.18)' : 'rgba(138,106,58,0.10)',
    '--login-shadow': isDark
      ? '0 24px 80px rgba(0,0,0,.55), inset 0 1px 0 rgba(255,255,255,.06)'
      : '0 24px 80px rgba(92,72,42,.18), inset 0 1px 0 rgba(255,255,255,.6)',
  } as CSSProperties

  const vignette = isDark
    ? 'radial-gradient(ellipse at 50% 42%, rgba(212,168,83,.06), transparent 55%), radial-gradient(ellipse at 50% 45%, transparent 30%, rgba(6,9,16,.64) 100%)'
    : `radial-gradient(ellipse at 50% 42%, ${tokens.primary}12, transparent 55%), radial-gradient(ellipse at 50% 45%, transparent 35%, ${tokens.appBg}cc 100%)`

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    setHint('')
    try {
      const response = await api.post('/api/v1/auth/login', { username, password })
      const data = response.data.data
      if (remember) localStorage.setItem(REMEMBER_KEY, username)
      else localStorage.removeItem(REMEMBER_KEY)
      dispatch(setIdentity({ role: data.role, username, feedback_submit_only: data.feedback_submit_only }))
      // 落地页交由根路由按刷新后的功能配置决定
      navigate('/', { replace: true })
    } catch (err: unknown) {
      setError(describeApiError(err, '登录失败，请检查用户名与密码'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Box className="login-page" style={cssVars}>
      <LoginStarfield />
      <div className="login-vignette" style={{ background: vignette }} aria-hidden="true" />
      <div className="login-switcher"><ThemeSwitcher /></div>

      <main className="login-wrap">
        <form className="login-card" onSubmit={submit} noValidate>
          <h1 className="login-brand">校史经纬</h1>
          <p className="login-subtitle">
            1976<span className="dot">—</span>2026<span className="dot">·</span>五十载信息汇聚与重组
          </p>

          <label className="login-field">
            <span>用户名</span>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder={DEFAULT_USERNAME}
              autoComplete="username"
              onFocus={(e) => e.currentTarget.select()}
              required
            />
          </label>
          <label className="login-field">
            <span>密码</span>
            <span className="login-password-wrap">
              <input
                type={showPassword ? 'text' : 'password'}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                autoComplete="current-password"
                required
              />
              <button
                type="button"
                className="login-password-toggle"
                aria-label={showPassword ? '隐藏密码' : '显示密码'}
                onClick={() => setShowPassword((value) => !value)}
              >
                {showPassword ? '隐藏' : '显示'}
              </button>
            </span>
          </label>

          {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
          {hint && (
            <p className="login-subtitle" style={{ marginBottom: 12, color: 'var(--login-gold)' }}>
              {hint}
            </p>
          )}

          <div className="login-row">
            <label className="login-check">
              <input
                type="checkbox"
                checked={remember}
                onChange={(e) => setRemember(e.target.checked)}
              />
              记住我
            </label>
            <button type="button" className="login-link" onClick={() => setHint('请联系系统管理员重置密码')}>
              忘记密码？
            </button>
          </div>

          <button type="submit" className="login-submit" disabled={busy}>
            {busy ? '进入中…' : '进入经纬'}
          </button>

          <p className="login-foot">
            {publicPath ? (
              <>无账号？<button type="button" className="login-link" onClick={() => navigate(publicPath)}>以访客身份浏览公开资料</button></>
            ) : (
              <>校友 / 研究者首次使用？请联系管理员开通账号</>
            )}
            <span className="meta">校史档案检索与分析平台 · 拖动背景探索 3D 视差</span>
          </p>
        </form>
      </main>
    </Box>
  )
}
