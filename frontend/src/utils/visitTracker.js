import { nextTick, onMounted, unref, watch } from 'vue'

const SESSION_KEY = 'visit_tracker_session_id'
const HEARTBEAT_MS = 30000
const FLUSH_MS = 5000
const MAX_BUFFER = 20

function stripNul(value) {
  return typeof value === 'string' ? value.replace(/\u0000/g, '') : value
}

function sanitizeValue(value, seen = new WeakSet()) {
  if (typeof value === 'string') return stripNul(value)
  if (value === null || typeof value !== 'object') return value
  if (seen.has(value)) return null
  seen.add(value)
  try {
    if (Array.isArray(value)) return value.map(item => sanitizeValue(item, seen))
    const result = {}
    for (const [key, item] of Object.entries(value)) {
      result[stripNul(String(key))] = sanitizeValue(item, seen)
    }
    return result
  } finally {
    seen.delete(value)
  }
}

function createSessionId() {
  try {
    if (typeof crypto !== 'undefined' && crypto.randomUUID) {
      return crypto.randomUUID()
    }
  } catch {
    // ignore
  }
  return `s_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`
}

function getSessionId() {
  try {
    let value = sessionStorage.getItem(SESSION_KEY)
    if (value) {
      const cleaned = stripNul(value)
      if (cleaned !== value) {
        value = cleaned
        sessionStorage.setItem(SESSION_KEY, value)
      }
    }
    if (!value) {
      value = createSessionId()
      sessionStorage.setItem(SESSION_KEY, value)
    }
    return value
  } catch {
    return createSessionId()
  }
}

function normalizeText(value) {
  return stripNul(String(value || '')).replace(/\s+/g, ' ').trim().slice(0, 80)
}

function parseContext(raw) {
  if (raw == null || raw === '') return null
  if (typeof raw === 'object') return sanitizeValue(raw)
  try {
    return sanitizeValue(JSON.parse(raw))
  } catch {
    return stripNul(String(raw))
  }
}

function tabKeyFromElement(el) {
  const id = el.getAttribute('id') || ''
  if (id.startsWith('tab-')) return id.slice(4)
  const controls = el.getAttribute('aria-controls') || ''
  if (controls.startsWith('pane-')) return controls.slice(5)
  return normalizeText(el.textContent) || 'tab'
}

class VisitTracker {
  constructor() {
    this.current = null
    this.routeInfo = null
    this.clickBuffer = []
    this.flushTimer = null
    this.heartbeatTimer = null
    this.started = false
    this.pageHideHandler = null
    this.visibilityHandler = null
    this.clickHandler = null
    this.chartHandler = null
    this.queue = Promise.resolve()
  }

  async post(path, body, keepalive = false) {
    const token = localStorage.getItem('token')
    const res = await fetch(`/api${path}`, {
      method: 'POST',
      keepalive,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {})
      },
      body: JSON.stringify(sanitizeValue(body))
    })
    if (!res.ok) {
      throw new Error(`visit tracker request failed: ${res.status}`)
    }
    return res.json().catch(() => ({}))
  }

  start(router) {
    if (this.started) return () => {}
    if (!localStorage.getItem('token')) return () => {}
    this.started = true
    this.router = router
    this.pageHideHandler = () => {
      this.leaveCurrent(true)
      this.flushClicks(true)
    }
    this.visibilityHandler = () => {
      if (document.visibilityState === 'hidden') {
        this.leaveCurrent(false)
        this.flushClicks(false)
      } else if (this.routeInfo) {
        this.enterRoute(this.routeInfo, { force: true })
      }
    }
    this.clickHandler = (event) => this.handleDocumentClick(event)
    this.chartHandler = (event) => {
      const detail = event?.detail || {}
      this.trackClick(detail)
    }

    window.addEventListener('pagehide', this.pageHideHandler)
    window.addEventListener('beforeunload', this.pageHideHandler)
    document.addEventListener('visibilitychange', this.visibilityHandler)
    document.addEventListener('click', this.clickHandler, true)
    window.addEventListener('app:track-click', this.chartHandler)
    this.heartbeatTimer = setInterval(() => {
      this.heartbeat()
      this.flushClicks(false)
    }, HEARTBEAT_MS)

    const removeAfterEach = typeof router?.afterEach === 'function' ? router.afterEach((to, from) => {
      if (to.path === '/login') {
        this.leaveCurrent(false)
        this.routeInfo = null
        return
      }
      this.enterRoute(this.routeInfoFromRoute(to))
    }) : null

    if (router?.currentRoute?.value) {
      const current = router.currentRoute.value
      if (current.path !== '/login') {
        this.enterRoute(this.routeInfoFromRoute(current))
      }
    }

    return () => {
      removeAfterEach?.()
      this.stop()
    }
  }

  stop() {
    if (!this.started) return
    this.started = false
    this.leaveCurrent(true)
    this.flushClicks(true)
    clearInterval(this.heartbeatTimer)
    clearTimeout(this.flushTimer)
    this.heartbeatTimer = null
    this.flushTimer = null
    window.removeEventListener('pagehide', this.pageHideHandler)
    window.removeEventListener('beforeunload', this.pageHideHandler)
    document.removeEventListener('visibilitychange', this.visibilityHandler)
    document.removeEventListener('click', this.clickHandler, true)
    window.removeEventListener('app:track-click', this.chartHandler)
  }

  routeInfoFromRoute(route) {
    const meta = route?.meta || {}
    return {
      pageKey: String(route?.name || route?.path || 'unknown'),
      pagePath: route?.path || '',
      pageTitle: meta.title || String(route?.name || route?.path || ''),
      tabKey: null,
      tabTitle: null
    }
  }

  enqueue(fn) {
    this.queue = this.queue.then(fn).catch(() => {})
    return this.queue
  }

  enterRoute(info, { force = false } = {}) {
    if (!info) return
    const same = this.routeInfo && this.current
      && this.routeInfo.pageKey === info.pageKey
      && this.routeInfo.pagePath === info.pagePath
    this.routeInfo = { ...info }
    if (same && !force) return
    this.enqueue(async () => {
      await this.leaveCurrent(false)
      await this.enterCurrent({ ...info, tabKey: null, tabTitle: null })
    })
  }

  async enterCurrent(info) {
    const page = {
      ...info,
      sessionId: getSessionId(),
      id: null,
      tabKey: info.tabKey || null,
      tabTitle: info.tabTitle || null
    }
    this.current = page
    try {
      const data = await this.post('/visits/enter', {
        session_id: page.sessionId,
        page_key: page.pageKey,
        page_path: page.pagePath,
        page_title: page.pageTitle,
        tab_key: page.tabKey,
        tab_title: page.tabTitle
      })
      if (this.current === page) {
        page.id = data.id
      }
    } catch {
      // 采集失败不阻塞业务
    }
  }

  async leaveCurrent(keepalive = false) {
    const page = this.current
    if (!page) return
    this.current = null
    if (!page.id) return
    try {
      await this.post(
        `/visits/${page.id}/leave`,
        { tab_key: page.tabKey, tab_title: page.tabTitle },
        keepalive
      )
    } catch {
      // 采集失败不阻塞业务
    }
  }

  setTab(tabKey, tabTitle, { split = true } = {}) {
    const page = this.current
    if (!page) return
    if (page.tabKey === tabKey) return
    if (!split) {
      page.tabKey = tabKey
      page.tabTitle = tabTitle
      if (page.id) {
        this.post(`/visits/${page.id}/tab`, { tab_key: tabKey, tab_title: tabTitle }).catch(() => {})
      }
      return
    }
    const info = {
      pageKey: page.pageKey,
      pagePath: page.pagePath,
      pageTitle: page.pageTitle,
      tabKey,
      tabTitle
    }
    this.enqueue(async () => {
      await this.leaveCurrent(false)
      await this.enterCurrent(info)
    })
  }

  heartbeat() {
    const page = this.current
    if (!page || !page.id) return
    this.post(`/visits/${page.id}/heartbeat`, {
      tab_key: page.tabKey,
      tab_title: page.tabTitle
    }).catch(() => {})
  }

  handleDocumentClick(event) {
    const target = event.target
    if (!(target instanceof Element)) return
    if (target.closest('.echart-container')) return
    if (target.closest('[data-track-skip]')) return
    const el = target.closest(
      'button, a, .el-menu-item, .el-tabs__item, .el-checkbox, .el-radio, [data-track]'
    )
    if (!el) return
    if (el.matches('[disabled], .is-disabled, .is-disabled *')) return
    if (el.closest('[disabled], .is-disabled')) return

    const tabItem = el.closest('.el-tabs__item')
    const rawLabel = el.dataset.trackLabel
      || el.getAttribute('title')
      || el.getAttribute('aria-label')
      || (el.textContent || '')
    const label = normalizeText(rawLabel)
    const trackKey = el.dataset.trackKey || (
      tabItem
        ? `tab:${tabKeyFromElement(tabItem)}`
        : `click:${el.tagName.toLowerCase()}:${label || 'unknown'}`
    )
    this.trackClick({
      eventKey: trackKey,
      eventLabel: label || trackKey,
      eventContext: parseContext(el.dataset.trackContext)
    })
  }

  trackClick(detail = {}) {
    const eventKey = stripNul(String(detail.eventKey || '')).slice(0, 200)
    if (!eventKey) return
    const page = this.current
    const event = {
      session_id: getSessionId(),
      visit_id: page?.id || null,
      page_key: stripNul(page?.pageKey || this.routeInfo?.pageKey || null),
      page_path: stripNul(page?.pagePath || this.routeInfo?.pagePath || null),
      page_title: stripNul(page?.pageTitle || this.routeInfo?.pageTitle || null),
      tab_key: stripNul(page?.tabKey || null),
      tab_title: stripNul(page?.tabTitle || null),
      event_key: eventKey,
      event_label: normalizeText(detail.eventLabel || eventKey),
      event_context: sanitizeValue(detail.eventContext ?? null),
      event_type: stripNul(detail.eventType || 'click')
    }
    this.clickBuffer.push(event)
    if (this.clickBuffer.length >= MAX_BUFFER) {
      this.flushClicks(false)
    } else if (!this.flushTimer) {
      this.flushTimer = setTimeout(() => {
        this.flushTimer = null
        this.flushClicks(false)
      }, FLUSH_MS)
    }
  }

  flushClicks(keepalive = false) {
    if (!this.clickBuffer.length) return
    const events = this.clickBuffer.splice(0, this.clickBuffer.length)
    if (this.flushTimer) {
      clearTimeout(this.flushTimer)
      this.flushTimer = null
    }
    this.post('/visits/clicks', { events }, keepalive).catch(() => {
      // 不重试，避免阻塞页面关闭
    })
  }
}

export const visitTracker = new VisitTracker()

export function startVisitTracking(router) {
  return visitTracker.start(router)
}

export function trackClick(detail) {
  visitTracker.trackClick(detail)
}

export function useTabVisit(activeTab, labels = {}) {
  const resolveLabel = (val) => labels[val] || String(val ?? '')
  const initial = unref(activeTab)
  onMounted(() => {
    nextTick(() => {
      if (initial !== undefined && initial !== null && initial !== '') {
        visitTracker.setTab(String(initial), resolveLabel(initial), { split: false })
      }
    })
  })
  watch(activeTab, (val, old) => {
    if (val === old || val === undefined || val === null || val === '') return
    visitTracker.setTab(String(val), resolveLabel(val), { split: true })
  })
}
