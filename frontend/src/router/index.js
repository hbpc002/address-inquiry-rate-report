import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '../stores/user'
import { resolveRouteAccess } from './access'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('../views/Login.vue')
  },
  {
    path: '/no-permission',
    name: 'NoPermission',
    component: () => import('../views/NoPermission.vue')
  },
  {
    path: '/',
    name: 'Main',
    component: () => import('../views/Main.vue'),
    children: [
      {
        path: '',
        name: 'Dashboard',
        component: () => import('../views/Dashboard.vue'),
        meta: { permission: 'dashboard.view', title: '仪表盘' }
      },
      {
        path: 'employees',
        name: 'Employees',
        component: () => import('../views/Employees.vue'),
        meta: { permission: 'employees.view', title: '员工管理' }
      },
      {
        path: 'contract-reminders',
        name: 'ContractReminders',
        component: () => import('../views/ContractReminders.vue'),
        meta: { permission: 'contract_reminders.view', title: '合约到期提醒' }
      },
      {
        path: 'schedules',
        name: 'Schedules',
        component: () => import('../views/Schedules.vue'),
        meta: { permission: 'schedules.view', title: '排班管理' }
      },
      {
        path: 'checkins',
        name: 'Checkins',
        component: () => import('../views/Checkins.vue'),
        meta: { permission: 'checkins.view', title: '签到记录' }
      },
      {
        path: 'checkin-report',
        name: 'CheckinReport',
        component: () => import('../views/CheckinReport.vue'),
        meta: { permission: 'checkin_report.view', title: '排班调度' }
      },
      {
        path: 'workloads',
        name: 'Workloads',
        component: () => import('../views/Workloads.vue'),
        meta: { permission: 'workload.view', title: '工作量详单' }
      },
      {
        path: 'workload-report',
        name: 'WorkloadReport',
        component: () => import('../views/WorkloadReport.vue'),
        meta: { permission: 'workload_report.view', title: '团队管理' }
      },
      {
        path: 'broadband-orders',
        name: 'BroadbandOrders',
        component: () => import('../views/BroadbandOrders.vue'),
        meta: { permission: 'broadband.view', title: '无缝订单' }
      },
      {
        path: 'broadband-report',
        name: 'BroadbandReport',
        component: () => import('../views/BroadbandReport.vue'),
        meta: { permission: 'broadband_report.view', title: '宽带营销画像' }
      },
      {
        path: 'broadband-compare',
        name: 'BroadbandCompare',
        component: () => import('../views/BroadbandCompare.vue'),
        meta: { permission: 'broadband_report.view', title: '下单/竣工对比' }
      },
      {
        path: 'marketing-orders',
        name: 'MarketingDetails',
        component: () => import('../views/MarketingDetails.vue'),
        meta: { permission: 'marketing.view', title: '营销明细' }
      },
      {
        path: 'marketing-openings',
        name: 'MarketingOpenings',
        component: () => import('../views/MarketingOpenings.vue'),
        meta: { permission: 'marketing_opening.view', title: '开口率明细' }
      },
      {
        path: 'marketing-report',
        name: 'MarketingReport',
        component: () => import('../views/MarketingReport.vue'),
        meta: { permission: 'marketing_report.view', title: '营销统计' }
      },
      {
        path: 'marketing-opening-report',
        name: 'MarketingOpeningReport',
        component: () => import('../views/MarketingOpeningReport.vue'),
        meta: { permission: 'marketing_opening_report.view', title: '开口率报表' }
      },
      {
        path: 'marketing-overall',
        name: 'MarketingOverallReport',
        component: () => import('../views/MarketingOverallReport.vue'),
        meta: { permission: 'marketing_overall.view', title: '总体营销' }
      },
      {
        path: 'cross-marketing-report',
        name: 'CrossMarketingReport',
        component: () => import('../views/CrossMarketingReport.vue'),
        meta: { permission: 'cross_marketing_report.view', title: '交叉营销日报' }
      },
      {
        path: 'old-package-migration-report',
        name: 'OldPackageMigrationReport',
        component: () => import('../views/OldPackageMigrationReport.vue'),
        meta: { permission: 'old_package_migration_report.view', title: '旧套餐迁转报表' }
      },
      {
        path: 'old-package-migrations',
        name: 'OldPackageMigrations',
        component: () => import('../views/OldPackageMigrations.vue'),
        meta: { permission: 'old_package_migration.view', title: '旧套餐迁转数据' }
      },
      {
        path: 'marketing-settings',
        name: 'MarketingSettings',
        component: () => import('../views/MarketingSettings.vue'),
        meta: { permission: 'marketing_settings.view', title: '营销设置' }
      },
      {
        path: 'work-hour-settings',
        name: 'WorkHourSettings',
        component: () => import('../views/WorkHourSettings.vue'),
        meta: { permission: 'work_hour_settings.view', title: '工时预警设置' }
      },
      {
        path: 'reports',
        name: 'Reports',
        component: () => import('../views/Reports.vue'),
        meta: { permission: 'reports.view', title: '考勤报表' }
      },
      {
        path: 'access-stats',
        name: 'AccessStats',
        component: () => import('../views/AccessStats.vue'),
        meta: { permission: 'access_stats.view', title: '访问统计' }
      },
      {
        path: 'system',
        name: 'System',
        component: () => import('../views/System.vue'),
        meta: { permission: 'system.view', title: '系统管理' }
      },
      {
        path: 'users',
        name: 'Users',
        component: () => import('../views/Users.vue'),
        meta: { permission: 'users.view', title: '用户管理' }
      },
      {
        path: 'roles',
        name: 'Roles',
        component: () => import('../views/Roles.vue'),
        meta: { permission: 'roles.view', title: '角色管理' }
      },
      {
        path: 'department-groups',
        name: 'DepartmentGroups',
        component: () => import('../views/DepartmentGroups.vue'),
        meta: { permission: 'department_groups.view', title: '部门设置' }
      },
      {
        path: 'salary-settings',
        name: 'SalarySettings',
        component: () => import('../views/SalarySettings.vue'),
        meta: { permission: 'salary_config.view', title: '绩效配置' }
      },
      {
        path: 'field-annotations',
        name: 'FieldAnnotations',
        component: () => import('../views/FieldAnnotations.vue'),
        meta: { permission: 'field_annotations.view', title: '字段批注' }
      },
      {
        path: 'training-records',
        name: 'TrainingRecords',
        component: () => import('../views/TrainingRecords.vue'),
        meta: { permission: 'training_records.view', title: '培训记录' }
      },
      {
        path: 'agent',
        name: 'Agent',
        component: () => import('../views/AgentChat.vue'),
        meta: { permission: 'agent.use', title: '哟你通通' }
      },
      {
        path: 'llm-settings',
        name: 'LLMSettings',
        component: () => import('../views/LLMSettings.vue'),
        meta: { permission: 'agent.config', title: '模型与界面配置' }
      }
    ]
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach(async (to, from, next) => {
  const userStore = useUserStore()

  if (userStore.isLoggedIn && !userStore.user) {
    await userStore.fetchCurrentUser()
  }

  const result = resolveRouteAccess(to, userStore)
  if (result === true) {
    next()
  } else {
    next(result)
  }
})

export function getTrackablePages() {
  return router
    .getRoutes()
    .filter(r => r.name && r.meta?.permission)
    .map(r => ({ value: String(r.name), label: r.meta.title || String(r.name) }))
    .sort((a, b) => a.label.localeCompare(b.label, 'zh'))
}

export function resolvePageTitle({ pageKey, pagePath } = {}) {
  if (pagePath) {
    try {
      const title = router.resolve(pagePath).meta?.title
      if (title) return title
    } catch {
      // ignore invalid path
    }
  }
  if (pageKey) {
    const key = String(pageKey).toLowerCase()
    const match = router.getRoutes().find(r => String(r.name || '').toLowerCase() === key)
    if (match?.meta?.title) return match.meta.title
  }
  return ''
}

export default router