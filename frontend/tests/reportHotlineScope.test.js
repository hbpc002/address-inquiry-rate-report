import { describe, it, expect } from 'vitest'
import fs from 'fs'
import path from 'path'

describe('Report hotline lookup scope', () => {
  const files = ['WorkloadReport.vue', 'CheckinReport.vue']

  files.forEach(file => {
    it(`${file} requests hotline-scoped teams and leaders`, () => {
      const source = fs.readFileSync(path.resolve(__dirname, '../src/views', file), 'utf-8')
      expect(source).toContain("api.get('/employees/teams', { params: { include_dept: true, scope: 'hotline' } })")
      expect(source).toContain("api.get('/employees/leaders', { params: { scope: 'hotline' } })")
      expect(source).not.toContain("api.get('/employees/teams', { params: { include_dept: true, scope: 'legacy' } })")
      expect(source).not.toContain("api.get('/employees/leaders', { params: { scope: 'legacy' } })")
    })
  })
})
