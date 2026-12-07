/** 将后端 422/400 的 detail（可能是字符串、数组或对象）转为可渲染文本。 */
export function describeApiError(err: unknown, fallback: string): string {
  const response = (err as {
    response?: { data?: { detail?: unknown; message?: unknown } }
  })?.response
  const detail = response?.data?.detail
  if (typeof detail === 'string' && detail) return detail
  if (Array.isArray(detail)) {
    const parts = detail.map((item) => {
      if (typeof item === 'string') return item
      const obj = item as { loc?: unknown[]; msg?: string }
      const loc = Array.isArray(obj.loc) ? obj.loc.join('.') : ''
      return obj.msg ? `${loc ? `${loc}: ` : ''}${obj.msg}` : JSON.stringify(item)
    })
    return parts.filter(Boolean).join('；') || fallback
  }
  if (detail && typeof detail === 'object') return JSON.stringify(detail)
  if (typeof response?.data?.message === 'string') return response.data.message
  return fallback
}
