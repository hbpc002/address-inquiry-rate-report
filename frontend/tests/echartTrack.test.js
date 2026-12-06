import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const { instance, getHandler, initMock } = vi.hoisted(() => {
  const handlers = {}
  const inst = {
    on: vi.fn((type, cb) => { handlers[type] = cb }),
    off: vi.fn(),
    setOption: vi.fn(),
    resize: vi.fn(),
    dispose: vi.fn(),
    getZr: vi.fn(() => ({}))
  }
  return {
    instance: inst,
    getHandler: (type) => handlers[type],
    initMock: vi.fn(() => inst)
  }
})

vi.mock('@/utils/echarts', () => ({
  default: {
    use: vi.fn(),
    init: initMock
  }
}))

import Echart from '@/components/Echart.vue'

function pointerDown(el, x, y) {
  el.dispatchEvent(new MouseEvent('pointerdown', { bubbles: true, button: 0, clientX: x, clientY: y }))
}

function click(el, x, y) {
  el.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: x, clientY: y }))
}

describe('Echart 图表点击上报', () => {
  beforeEach(() => {
    initMock.mockClear()
    instance.on.mockClear()
  })

  it('点击数据点时派发图表标识、名称和数据上下文', async () => {
    const wrapper = mount(Echart, {
      props: {
        options: { title: { text: '每日出勤趋势' } },
        trackKey: 'reports.daily_trend',
        trackLabel: '日报表-每日出勤趋势'
      }
    })
    await flushPromises()

    const zrClick = getHandler('click')
    const params = {
      componentType: 'series',
      seriesName: '出勤',
      name: '12-05',
      dataIndex: 1,
      value: 25
    }

    const detailPromise = new Promise((resolve) => {
      window.addEventListener('app:track-click', (event) => resolve(event.detail), { once: true })
    })

    pointerDown(wrapper.element, 100, 100)
    zrClick(params)
    click(wrapper.element, 100, 100)

    const detail = await detailPromise
    expect(detail.eventKey).toBe('chart:reports.daily_trend:出勤')
    expect(detail.eventLabel).toBe('日报表-每日出勤趋势-12-05')
    expect(detail.eventType).toBe('chart')
    expect(detail.eventContext.seriesName).toBe('出勤')
    expect(detail.eventContext.name).toBe('12-05')
    expect(detail.eventContext.dataIndex).toBe(1)
    expect(wrapper.emitted('click')).toHaveLength(1)
  })

  it('空白区域点击不派发图表事件', async () => {
    const wrapper = mount(Echart, {
      props: { options: {}, trackKey: 'reports.blank', trackLabel: '空白图' }
    })
    await flushPromises()

    let tracked = false
    const listener = () => { tracked = true }
    window.addEventListener('app:track-click', listener)
    pointerDown(wrapper.element, 100, 100)
    click(wrapper.element, 100, 100)
    window.removeEventListener('app:track-click', listener)

    expect(tracked).toBe(false)
    expect(wrapper.emitted('click')).toHaveLength(1)
  })
})
