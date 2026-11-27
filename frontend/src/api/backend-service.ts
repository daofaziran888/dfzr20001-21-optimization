import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

/** 仓储养护：按包装批翻仓日期范围筛选可备货箱记录。 */
export async function listShippableBoxes(
  turningStart = '',
  turningEnd = '',
): Promise<{ items: any[]; total: number; 口径: string }> {
  const params = new URLSearchParams()
  if (turningStart) params.set('turning_start', turningStart)
  if (turningEnd) params.set('turning_end', turningEnd)
  const response = await request(`/api/storage/shippable?${params.toString()}`)
  if (!response.ok) throw new Error('可备货记录读取失败')
  return await response.json()
}

/** 发运工作台养护日期核对条：实时读当前口径，判断能否确认发运。 */
export async function checkBoxMaintenance(
  boxNo: string,
  selectedDate = '',
): Promise<any> {
  const params = new URLSearchParams({ box_no: boxNo })
  if (selectedDate) params.set('selected_date', selectedDate)
  const response = await request(`/api/storage/check-box?${params.toString()}`)
  if (!response.ok) throw new Error('养护核对失败')
  return await response.json()
}

/** 重新入库检索：原版养护凭据 + 当前待办 + 已办理发运快照。 */
export async function fetchMaintenanceEvidence(boxNo: string): Promise<any> {
  const params = new URLSearchParams({ box_no: boxNo })
  const response = await request(`/api/storage/evidence?${params.toString()}`)
  if (!response.ok) throw new Error('养护证据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}
