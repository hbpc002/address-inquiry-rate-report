import { resolvePageTitle } from '../router'

export function pageDisplayName(row = {}) {
  return (
    resolvePageTitle({ pageKey: row.page_key, pagePath: row.page_path }) ||
    row.page_title ||
    row.page_key ||
    '-'
  )
}

export function eventPathLabel(item = {}) {
  return [
    pageDisplayName(item),
    item.tab_title || item.tab_key,
    item.event_label || item.event_key
  ]
    .filter(Boolean)
    .join(' / ')
}

export function toggleFilterValue(current, next) {
  if (next === undefined || next === null || next === '') return ''
  return String(current ?? '') === String(next) ? '' : next
}
