<template>
  <section class="page" data-module="shipment">
    <header class="page-head">
      <div>
        <h2>发运工作台</h2>
        <p class="page-desc">
          用养护日期核对条按本箱所属包装批的翻仓日期决定能否确认发运；同一箱最多发运一次，
          确认后固化当次翻仓与养护依据，之后日期变化不影响已办理凭据。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">登记发运单</button>
      </div>
    </header>

    <!-- 养护日期核对条 -->
    <form class="check-bar" @submit.prevent="runCheck">
      <label class="filter-item">
        <span>箱号</span>
        <input v-model="boxNo" data-testid="check-box-no" placeholder="输入箱号，如 BOX-A001" required />
      </label>
      <label class="filter-item">
        <span>核对条选中翻仓日期</span>
        <input v-model="selectedDate" data-testid="check-selected-date" type="date" />
      </label>
      <button class="btn primary" data-testid="run-check" type="submit">养护核对</button>
    </form>

    <div v-if="checkResult" class="check-result" :class="checkResult.可确认发运 ? 'pass' : 'block'">
      <div class="check-head">
        <span class="tag" :class="checkResult.可确认发运 ? 'ok' : 'danger'">
          {{ checkResult.可确认发运 ? '可确认发运' : '不可确认发运' }}
        </span>
        <span v-if="checkResult.需重新筛选" class="tag warn">日期已变化，需重新筛选</span>
        <span v-if="checkResult.串库" class="tag danger">箱号串库</span>
      </div>
      <p class="check-line">包装批：{{ checkResult.包装批 || '—' }}（ID {{ checkResult.packing_id ?? '—' }}）</p>
      <p class="check-line">当前生效翻仓日期：<strong>{{ checkResult.包装批翻仓日期 || '无已确认依据' }}</strong>
        ，今日 {{ checkResult.今日 }}，{{ checkResult.养护到期 ? '已到期' : '未到期' }}</p>
      <p class="check-line">{{ checkResult.原因 }}</p>

      <div v-if="checkResult.当前待办?.length" class="todo-box">
        <strong>当前待做事项：</strong>
        <ul>
          <li v-for="(todo, i) in checkResult.当前待办" :key="i">
            <span class="tag warn">{{ todo.类型 }}</span>{{ todo.说明 }}
          </li>
        </ul>
      </div>

      <div class="check-actions">
        <button class="btn ghost" type="button" @click="viewEvidence(checkResult.箱号)">查看原版证据/发运凭据</button>
      </div>
    </div>
    <p v-if="checkError" class="error-text">{{ checkError }}</p>

    <h3 class="block-title">发运单（已确认发运带当次养护快照）</h3>
    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>养护核对</th>
          <th>当次快照翻仓日期</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row['养护核对'] || '—' }}</td>
          <td>{{ (row as any)['养护快照']?.['翻仓日期'] || '—' }}</td>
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
            <button v-if="row['箱号']" class="link" type="button" @click="viewEvidence(String(row['箱号']))">在途核对</button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 4" class="empty-state">暂无发运单</td>
        </tr>
      </tbody>
    </table>

    <div v-if="evidence" class="modal-backdrop" @click.self="evidence = null">
      <div class="modal evidence-modal">
        <h3>箱号 {{ evidence.箱号 }} 在途核对</h3>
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
        <h4>已实际办理的发运（当次真正办了什么）</h4>
        <div v-for="cred in evidence.发运凭据" :key="cred.发运单ID" class="cred-card">
          <p>发运单 {{ cred.登记编号 || cred.发运单ID }}（{{ cred.status }}）</p>
          <p v-if="cred.养护快照" class="caliber-note">
            当次依据翻仓日期 <strong>{{ cred.养护快照.翻仓日期 }}</strong>
            ，核对日期 {{ cred.养护快照.核对日期 }}，依据 {{ cred.养护快照.养护登记编号 || cred.养护快照.养护记录ID }}
          </p>
        </div>
        <p v-if="!evidence.发运凭据.length" class="caliber-note">尚无已办理发运</p>
        <div class="page-actions"><button class="btn primary" type="button" @click="evidence = null">关闭</button></div>
      </div>
    </div>

    <div v-if="showCreate" class="modal-backdrop" @click.self="showCreate = false">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记发运单</h3>
        <label v-for="field in createFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <p class="caliber-note">保存草稿后点「确认发运」，系统会再次实时核对养护门禁并固化快照。</p>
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
  checkBoxMaintenance,
  createEntry,
  fetchMaintenanceEvidence,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const meta = moduleMeta('shipment')
const createFields = meta.fields
const rows = ref<EntryRow[]>([])
const boxNo = ref('')
const selectedDate = ref('')
const checkResult = ref<any>(null)
const checkError = ref('')
const errorMessage = ref('')
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const evidence = ref<any>(null)

async function reload() {
  const payload = await listEntries('shipment')
  rows.value = payload.items
}

async function runCheck() {
  checkError.value = ''
  try {
    checkResult.value = await checkBoxMaintenance(boxNo.value.trim(), selectedDate.value)
  } catch (error) {
    checkError.value = error instanceof Error ? error.message : '养护核对失败'
  }
}

async function viewEvidence(box: string) {
  try {
    evidence.value = await fetchMaintenanceEvidence(box)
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
    const result = await createEntry('shipment', createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction('shipment', Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
    if (checkResult.value && String(row['箱号']) === checkResult.value.箱号) {
      await runCheck()
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.check-bar {
  display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end;
  background: #fff; border: 1px solid var(--border); border-radius: 8px;
  padding: 12px 16px; margin-bottom: 14px;
}
.check-result { border-radius: 8px; padding: 12px 16px; margin-bottom: 14px; border: 1px solid; }
.check-result.pass { background: #f0fdf4; border-color: #86efac; }
.check-result.block { background: #fef2f2; border-color: #fca5a5; }
.check-head { display: flex; gap: 8px; margin-bottom: 6px; }
.check-line { margin: 4px 0; font-size: 13px; }
.check-actions { margin-top: 8px; }
.todo-box { margin-top: 8px; font-size: 13px; }
.todo-box ul { margin: 6px 0 0; padding-left: 18px; display: grid; gap: 4px; }
.block-title { font-size: 14px; margin: 16px 0 8px; }
.tag { display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 11px; }
.tag.ok { background: #d4edda; color: #155724; }
.tag.danger { background: #f8d7da; color: #721c24; }
.tag.warn { background: #fff3cd; color: #856404; }
.caliber-note { color: var(--muted); font-size: 12px; }
.evidence-modal { width: min(720px, 100%); }
.todo-list { padding-left: 18px; display: grid; gap: 6px; font-size: 13px; }
.todo-list .tag { margin-right: 6px; }
.cred-card { border: 1px solid var(--border); border-left: 3px solid var(--brand);
  border-radius: 6px; padding: 8px 12px; margin-bottom: 8px; background: #f8fafc; }
.cred-card p { margin: 4px 0; font-size: 12px; }
</style>
