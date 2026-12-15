import { describe, it, expect } from 'vitest'
import {
  CROSS_MARKETING_DEFAULT_TARGETS,
  buildCrossMarketingTable,
  calculateCompletion,
  calculateTotalCompletion,
  formatCompletion,
  formatMetric,
  missingPreviousText
} from '../src/utils/crossMarketing'

describe('crossMarketing utils', () => {
  it('calculates completion rate with two decimals', () => {
    expect(calculateCompletion(2694, 3287)).toBe(81.96)
    expect(calculateCompletion(26948, 90000)).toBe(29.94)
    expect(calculateCompletion(26948, 45620)).toBe(59.07)
  })

  it('returns null for invalid or zero targets', () => {
    expect(calculateCompletion(null, 3287)).toBeNull()
    expect(calculateCompletion(100, 0)).toBeNull()
    expect(calculateCompletion('abc', 3287)).toBeNull()
  })

  it('calculates total completion from user count and conversion rate', () => {
    expect(calculateTotalCompletion(26948, 300096, 15.21)).toBe(59.04)
    expect(calculateTotalCompletion(26948, 0, 15.21)).toBeNull()
    expect(calculateTotalCompletion(26948, 300096, 0)).toBeNull()
  })

  it('formats completion and empty values', () => {
    expect(formatCompletion(81.96)).toBe('81.96%')
    expect(formatCompletion(null)).toBe('/')
    expect(formatMetric(19905)).toBe('19,905')
    expect(formatMetric(null)).toBe('-')
  })

  it('builds daily rows using daily target and total using conversion rate', () => {
    const report = {
      days: [
        { date: '2026-12-11', business_volume: null },
        { date: '2026-12-12', business_volume: 2694 }
      ],
      total: { business_volume: 26948, user_count: 300096 }
    }
    const rows = buildCrossMarketingTable(report, CROSS_MARKETING_DEFAULT_TARGETS)
    expect(rows).toHaveLength(3)
    expect(rows[0].completion).toBeNull()
    expect(rows[1].completion).toBe(81.96)
    expect(rows[2].is_total).toBe(true)
    expect(rows[2].date).toBe('合计')
    expect(rows[2].completion).toBe(59.04)
  })

  it('recalculates with temporary target adjustments', () => {
    const report = {
      days: [{ date: '2026-12-12', business_volume: 2694 }],
      total: { business_volume: 26948, user_count: 300096 }
    }
    const rows = buildCrossMarketingTable(report, { daily_target: 3000, conversion_rate: 10 })
    expect(rows[0].completion).toBe(89.8)
    expect(rows[1].completion).toBe(89.8)
  })

  it('keeps total completion empty when no records exist', () => {
    const rows = buildCrossMarketingTable({
      days: [],
      total: { imported: false, business_volume: 0 }
    })
    expect(rows).toHaveLength(1)
    expect(rows[0].completion).toBeNull()
    expect(formatCompletion(rows[0].completion)).toBe('/')
  })

  it('reports missing previous-day dates', () => {
    expect(missingPreviousText({ missing_previous_dates: ['2026-12-11'] })).toContain('2026-12-11')
    expect(missingPreviousText({ missing_previous_dates: [] })).toBe('')
  })
})
