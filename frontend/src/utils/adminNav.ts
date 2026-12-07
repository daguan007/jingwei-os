import type { FeatureItem } from '../context/FeaturesContext'

/** 管理功能导航分组：顺序即展示顺序，key 对应 module_key。 */
export const ADMIN_SECTIONS: { title: string; keys: string[] }[] = [
  { title: '数据治理', keys: ['admin_sync', 'review', 'admin_feedback'] },
  { title: '内容管理', keys: ['admin_research'] },
  { title: '模型与摘要', keys: ['admin_llm', 'admin_coverage'] },
  { title: '访问控制', keys: ['admin_features', 'admin_security', 'admin_materials', 'admin_users'] },
  { title: '运维审计', keys: ['admin_access'] },
  { title: '个人设置', keys: ['appearance'] },
]

/** 按分组定义排序管理项；未分组项排在末尾，保证不丢项。 */
export function orderAdminItems(items: FeatureItem[]): FeatureItem[] {
  const ordered: FeatureItem[] = []
  for (const section of ADMIN_SECTIONS) {
    for (const key of section.keys) {
      const found = items.find((item) => item.module_key === key)
      if (found && !ordered.some((item) => item.module_key === key)) ordered.push(found)
    }
  }
  for (const item of items) {
    if (!ordered.some((x) => x.module_key === item.module_key)) ordered.push(item)
  }
  return ordered
}

/** 按分组定义切片，供侧栏分组渲染；未分组模块归入末尾「其他」，避免静默丢失。 */
export function adminSectionGroups(items: FeatureItem[]): { title: string; items: FeatureItem[] }[] {
  const ordered = orderAdminItems(items)
  const grouped = new Set<string>()
  const groups = ADMIN_SECTIONS
    .map((section) => ({
      title: section.title,
      items: section.keys
        .map((key) => ordered.find((item) => item.module_key === key))
        .filter((item): item is FeatureItem => {
          if (!item) return false
          grouped.add(item.module_key)
          return true
        }),
    }))
    .filter((group) => group.items.length > 0)
  const ungrouped = ordered.filter((item) => !grouped.has(item.module_key))
  if (ungrouped.length > 0) {
    groups.push({ title: '其他', items: ungrouped })
  }
  return groups
}
