import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import PipelineDashboard from '@/views/PipelineDashboard.vue'
import StorageWorkbench from '@/views/StorageWorkbench.vue'
import ShipmentWorkbench from '@/views/ShipmentWorkbench.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/pipeline', name: 'pipeline', component: PipelineDashboard },
    // 仓储养护、发运交接有专属工作台（翻仓口径筛选与养护日期核对条），优先于动态路由匹配
    { path: '/storage', name: 'storage-workbench', component: StorageWorkbench },
    { path: '/shipment', name: 'shipment-workbench', component: ShipmentWorkbench },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
