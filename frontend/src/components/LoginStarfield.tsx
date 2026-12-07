import { useEffect, useRef, useState, type ReactElement } from 'react'
import { useAppTheme } from '../context/ThemeContext'
import type { SceneHandle } from '../three/loginScene'

/** 登录页三维背景。WebGL 不可用时降级为 CSS 渐变，不影响登录功能。 */
export default function LoginStarfield(): ReactElement {
  const { themeName } = useAppTheme()
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const [supported, setSupported] = useState(true)

  useEffect(() => {
    let cancelled = false
    let handle: SceneHandle | null = null
    // 动态加载：已登录用户不会下载 three.js
    import('../three/loginScene')
      .then(({ createLoginScene }) => {
        if (cancelled || !canvasRef.current) return
        try {
          handle = createLoginScene(canvasRef.current, themeName)
          setSupported(handle.supported)
        } catch {
          setSupported(false)
        }
      })
      .catch(() => setSupported(false))
    return () => {
      cancelled = true
      handle?.dispose()
    }
  }, [themeName])

  return (
    <>
      {!supported && <div className="login-bg-fallback" aria-hidden="true" />}
      <canvas ref={canvasRef} className="login-bg-canvas" aria-hidden="true" />
    </>
  )
}
