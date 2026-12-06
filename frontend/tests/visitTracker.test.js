import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { visitTracker } from '@/utils/visitTracker'

function mockFetch() {
  const fn = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ id: 9, inserted: 1 })
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

function resetTracker() {
  visitTracker.stop()
  visitTracker.started = false
  visitTracker.current = null
  visitTracker.routeInfo = null
  visitTracker.clickBuffer = []
  visitTracker.queue = Promise.resolve()
  clearTimeout(visitTracker.flushTimer)
  visitTracker.flushTimer = null
  localStorage.setItem('token', 'test-token')
  sessionStorage.clear()
}

describe('visitTracker', () => {
  beforeEach(() => {
    resetTracker()
  })

  afterEach(() => {
    visitTracker.stop()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('从路由生成页面信息', () => {
    const info = visitTracker.routeInfoFromRoute({
      name: 'Reports',
      path: '/reports',
      meta: { title: '考勤报表' }
    })
    expect(info.pageKey).toBe('Reports')
    expect(info.pagePath).toBe('/reports')
    expect(info.pageTitle).toBe('考勤报表')
  })

  it('点击事件带页面、Tab 和上下文，并批量上报', async () => {
    const fetchMock = mockFetch()
    visitTracker.current = {
      id: 5,
      sessionId: 's1',
      pageKey: 'Reports',
      pagePath: '/reports',
      pageTitle: '考勤报表',
      tabKey: 'daily',
      tabTitle: '日报表'
    }

    visitTracker.trackClick({
      eventKey: 'reports.export',
      eventLabel: '导出',
      eventContext: { row: 'E001' }
    })
    expect(visitTracker.clickBuffer).toHaveLength(1)

    visitTracker.flushClicks(false)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, options] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/visits/clicks')
    expect(options.headers.Authorization).toBe('Bearer test-token')
    const body = JSON.parse(options.body)
    expect(body.events).toHaveLength(1)
    expect(body.events[0].visit_id).toBe(5)
    expect(body.events[0].page_key).toBe('Reports')
    expect(body.events[0].tab_key).toBe('daily')
    expect(body.events[0].event_key).toBe('reports.export')
    expect(body.events[0].event_context).toEqual({ row: 'E001' })
  })

  it('初始 Tab 只更新当前访问记录，不切分', async () => {
    const fetchMock = mockFetch()
    visitTracker.current = {
      id: 7,
      sessionId: 's1',
      pageKey: 'System',
      pagePath: '/system',
      pageTitle: '系统管理',
      tabKey: null,
      tabTitle: null
    }

    visitTracker.setTab('logs', '操作日志', { split: false })
    expect(visitTracker.current.tabKey).toBe('logs')
    await Promise.resolve()
    expect(fetchMock.mock.calls.some(([url]) => url === '/api/visits/7/tab')).toBe(true)
  })

  it('Tab 切换结束上一段并进入新一段', async () => {
    const fetchMock = mockFetch()
    visitTracker.current = {
      id: 7,
      sessionId: 's1',
      pageKey: 'Reports',
      pagePath: '/reports',
      pageTitle: '考勤报表',
      tabKey: 'daily',
      tabTitle: '日报表'
    }

    visitTracker.setTab('month', '月度汇总', { split: true })
    await visitTracker.queue

    const urls = fetchMock.mock.calls.map(([url]) => url)
    expect(urls).toContain('/api/visits/7/leave')
    expect(urls).toContain('/api/visits/enter')
    expect(visitTracker.current.tabKey).toBe('month')
  })

  it('从可点击元素提取功能名、稳定标识和上下文', () => {
    mockFetch()
    visitTracker.current = {
      id: 1,
      pageKey: 'Employees',
      pagePath: '/employees',
      pageTitle: '员工管理',
      tabKey: 'active',
      tabTitle: '在职员工'
    }
    const btn = document.createElement('button')
    btn.dataset.trackKey = 'employees.edit'
    btn.dataset.trackLabel = '编辑员工'
    btn.dataset.trackContext = '{"emp_no":"E001"}'
    btn.textContent = '编辑'

    visitTracker.handleDocumentClick({ target: btn })
    expect(visitTracker.clickBuffer).toHaveLength(1)
    expect(visitTracker.clickBuffer[0].event_key).toBe('employees.edit')
    expect(visitTracker.clickBuffer[0].event_label).toBe('编辑员工')
    expect(visitTracker.clickBuffer[0].event_context).toEqual({ emp_no: 'E001' })
  })
})
