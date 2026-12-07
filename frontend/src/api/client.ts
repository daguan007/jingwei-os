import axios from 'axios'
import { store } from '../store'
import { clearAuth } from '../store/authSlice'

// 令牌由后端设置 HttpOnly Cookie；前端不再读取或保存 JWT。
const client = axios.create({
  baseURL: '',
  timeout: 30000,
  withCredentials: true,
})

let redirecting = false

client.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status
    const url = String(error.config?.url || '')
    const isProbe = url.includes('/auth/me') || url.includes('/api/v1/features')
    if (status === 401 && !isProbe && !redirecting) {
      redirecting = true
      store.dispatch(clearAuth())
      if (location.pathname !== '/login') {
        location.assign('/login')
      }
      window.setTimeout(() => { redirecting = false }, 2000)
    }
    return Promise.reject(error)
  },
)

export default client
