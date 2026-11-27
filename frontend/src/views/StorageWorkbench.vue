<template>
  <section class="page" data-module="storage">
    <header class="page-head">
      <div>
        <h2>仓储养护</h2>
        <p class="page-desc">
          查询、筛选与发运资格统一按「本箱所属包装批最新已确认养护记录的翻仓日期」；
          未确认的新养护不改变口径，箱号相同不能串库。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">登记养护记录</button>
      </div>
    </header>

    <!-- 按翻仓日期范围筛选可备货记录 -->
    <form class="range-bar" @submit.prevent="loadShippable">
      <label class="filter-item">
        <span>翻仓日期起（包装批口径）</span>
        <input v-model="rangeStart" data-testid="turning-start" type="date" />
      </label>
      <label class="filter-item">
        <span>翻仓日期止（包装批口径）</span>
        <input v-model="rangeEnd" data-testid="turning-end" type="date" />
      </label>
      <button class="btn primary" data-testid="shippable-query" type="submit">筛选可备货</button>
      <button class="btn ghost" type="button" @click="resetRange">重置范围</button>
      <span class="caliber-note">口径：{{ caliber }}</span>
    </form>

    <p v-if="shippableError" class="error-text">{{ shippableError }}</p>

    <h3 class="block-title">可备货箱记录（每箱只计一次）</h3>
    <table class="data-table">
      <thead>
        <tr>
          <th>箱号</th>
          <th>包装批</th>
          <th>包装批翻仓日期</th>
          <th>养护到期</th>
          <th>可备货</th>
          <th>判定说明</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in shippable" :key="item.箱号" :data-testid="`ship-row-${item.箱号}`">
          <td>{{ item.箱号 }}</td>
          <td>{{ item.包装批 }}</td>
          <td>{{ item.包装批翻仓日期 }}</td>
          <td>
            <span :class="item.养护到期 ? 'tag danger' : 'tag ok'">
              {{ item.养护到期 ? '已到期' : '未到期' }}
            </span>
          </td>
          <td>
            <span :class="item.可备货 ? 'tag ok' : 'tag danger'">
              {{ item.可备货 ? '可备货' : '不可备货' }}
            </span>
          </td>
          <td class="reason-cell">{{ item.不可备货原因.length ? item.不可备货原因.join('；') : '养护口径核对通过' }}</td>
          <td>
            <button class="link" type="button" @click="viewEvidence(item.箱号)">查看证据/待办</button>
          </td>
        </tr>
        <tr v-if="!shippable.length">
          <td colspan="7" class="empty-state">当前范围内没有可核对的箱记录</td>
        </tr>
      </tbody>
    </table>

    <h3 class="block-title">全部养护记录（统一口径列）</h3>
    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>包装批翻仓日期</th>
          <th>养护状态</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row['包装批翻仓日期'] || '—' }}</td>
          <td>
            <span class="tag" :class="statusTagClass(String(row['养护状态'] ?? ''))">{{ row['养护状态'] || '—' }}</span>
          </td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >{{ action }}</button>
            <button v-if="row['箱号']" class="link" type="button" @click="viewEvidence(String(row['箱号']))">证据</button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 4" class="empty-state">暂无养护记录</td>
        </tr>
      </tbody>
    </table>

    <!-- 证据与待办抽屉 -->
    <div v-if="evidence" class="modal-backdrop" @click.self="evidence = null">
      <div class="modal evidence-modal">
        <h3>箱号 {{ evidence.箱号 }} 的养护证据与待办</h3>
        <p class="caliber-note">
          当前生效翻仓日期：<strong>{{ evidence.当前生效翻仓日期 || '无已确认依据' }}</strong>
          <span v-if="evidence.串库" class="tag danger">存在串库</span>
        </p>

        <h4>当前待做事项</h4>
        <ul v-if="evidence.当前待办.length" class="todo-list">
          <li v-for="(todo, i) in evidence.当前待办" :key="i">
            <span class="tag warn">{{ todo.类型 }}</span>{{ todo.说明 }}
          </li>
        </ul>
        <p v-else class="caliber-note">暂无待办</p>

        <h4>原版养护记录（含草稿/待确认，保留原始状态）</h4>
        <table class="data-table compact">
          <thead><tr><th>登记编号</th><th>箱号</th><th>记录翻仓日期</th><th>状态</th></tr></thead>
          <tbody>
            <tr v-for="rec in evidence.原版养护记录" :key="rec.id">
              <td>{{ rec.登记编号 }}</td>
              <td>{{ rec.箱号 }}</td>
              <td>{{ rec.翻仓日期 }}</td>
              <td><span class="tag" :class="statusTagClass(rec.status)">{{ rec.status }}</span></td>
            </tr>
          </tbody>
        </table>

        <h4>已实际办理的发运凭据（按当时快照）</h4>
        <div v-if="evidence.发运凭据.length" v-for="cred in evidence.发运凭据" :key="cred.发运单ID" class="cred-card">
          <p>发运单 {{ cred.登记编号 || cred.发运单ID }}（{{ cred.status }}）</p>
          <p class="caliber-note">{{ cred.养护核对 }}</p>
          <p v-if="cred.养护快照" class="caliber-note">
            当次依据翻仓日期：<strong>{{ cred.养护快照.翻仓日期 }}</strong>
            ，核对日期 {{ cred.养护快照.核对日期 }}，依据记录 {{ cred.养护快照.养护登记编号 || cred.养护快照.养护记录ID }}
          </p>
        </div>
        <p v-else class="caliber-note">该箱尚无已办理发运</p>

        <div class="page-actions">
          <button class="btn primary" type="button" @click="evidence = null">关闭</button>
        </div>
      </div>
    </div>

    <div v-if="showCreate" class="modal-backdrop" @click.self="showCreate = false">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记养护记录</h3>
        <label v-for="field in createFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  createEntry,
  fetchMaintenanceEvidence,
  listEntries,
  listShippableBoxes,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const meta = moduleMeta('storage')
// 登记时不要求手工填包装批派生字段
const createFields = meta.fields
const rows = ref<EntryRow[]>([])
const shippable = ref<any[]>([])
const rangeStart = ref('')
const rangeEnd = ref('')
const caliber = ref('本箱所属包装批最新已确认养护记录的翻仓日期')
const shippableError = ref('')
const errorMessage = ref('')
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const evidence = ref<any>(null)

function statusTagClass(status?: string) {
  if (status === '已确认' || status === '未到期') return 'ok'
  if (status === '已到期') return 'danger'
  if (status === '待确认' || status === '草稿') return 'warn'
  return ''
}

async function reload() {
  const payload = await listEntries('storage', {
    翻仓日期_start: rangeStart.value,
    翻仓日期_end: rangeEnd.value,
  })
  rows.value = payload.items
}

async function loadShippable() {
  shippableError.value = ''
  try {
    const payload = await listShippableBoxes(rangeStart.value, rangeEnd.value)
    shippable.value = payload.items
    caliber.value = payload.口径
    await reload()
  } catch (error) {
    shippableError.value = error instanceof Error ? error.message : '筛选失败'
  }
}

function resetRange() {
  rangeStart.value = ''
  rangeEnd.value = ''
  void loadShippable()
}

async function viewEvidence(boxNo: string) {
  try {
    evidence.value = await fetchMaintenanceEvidence(boxNo)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '证据读取失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(createFields.map((field) => [field, '']))
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  try {
    const result = await createEntry('storage', createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await Promise.all([reload(), loadShippable()])
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction('storage', Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await Promise.all([reload(), loadShippable()])
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

onMounted(loadShippable)
</script>

<style scoped>
.range-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: flex-end;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 12px 16px;
  margin-bottom: 14px;
}
.caliber-note { color: var(--muted); font-size: 12px; }
.block-title { font-size: 14px; margin: 16px 0 8px; }
.reason-cell { max-width: 320px; color: var(--muted); }
.tag { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 11px; }
.tag.ok { background: #d4edda; color: #155724; }
.tag.danger { background: #f8d7da; color: #721c24; }
.tag.warn { background: #fff3cd; color: #856404; }
.evidence-modal { width: min(760px, 100%); }
.todo-list { padding-left: 18px; display: grid; gap: 6px; font-size: 13px; }
.todo-list .tag { margin-right: 6px; }
.compact th, .compact td { padding: 5px 8px; font-size: 12px; }
.cred-card { border: 1px solid var(--border); border-left: 3px solid var(--brand);
  border-radius: 6px; padding: 8px 12px; margin-bottom: 8px; background: #f8fafc; }
.cred-card p { margin: 4px 0; font-size: 12px; }
</style>
