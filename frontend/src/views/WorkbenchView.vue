<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="detailKeys(row).length"
              class="link"
              type="button"
              :data-testid="`detail-${row.id}`"
              @click="openDetail(row)"
            >
              查看核验详情
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="formAction" class="modal-backdrop" data-testid="form-action-modal">
      <form class="modal" @submit.prevent="submitFormAction">
        <h3>{{ formAction }} · {{ formRow?.[meta.fields[0]] ?? formRow?.id }}</h3>
        <label v-for="field in formActionFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="formValues[field]" :data-testid="`form-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="formAction = ''">取消</button>
          <button class="btn primary" data-testid="submit-form-action" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认执行' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="detailRow" class="modal-backdrop" data-testid="detail-modal">
      <div class="modal detail-modal">
        <h3>核验详情 · {{ detailRow[meta.fields[0]] ?? detailRow.id }}</h3>

        <template v-if="detailRow['待解错误']?.length">
          <h4 class="detail-title">待解错误</h4>
          <ul class="detail-list">
            <li v-for="(err, index) in detailRow['待解错误']" :key="index" class="error-text">{{ err }}</li>
          </ul>
        </template>

        <template v-if="detailRow['快照']">
          <h4 class="detail-title">冻结分层版本</h4>
          <table class="data-table detail-table">
            <thead><tr><th>层序编号</th><th>层底深度(米)</th><th>岩土名称</th></tr></thead>
            <tbody>
              <tr v-for="layer in detailRow['快照']['分层版本']" :key="layer['层序编号']">
                <td>{{ layer['层序编号'] }}</td>
                <td>{{ layer['层底深度'] }}</td>
                <td>{{ layer['岩土名称'] }}</td>
              </tr>
            </tbody>
          </table>
          <h4 class="detail-title">土样归层</h4>
          <table class="data-table detail-table">
            <thead><tr><th>样品编号</th><th>取样深度(米)</th><th>归层层序</th></tr></thead>
            <tbody>
              <tr v-for="sample in detailRow['快照']['土样归层']" :key="sample['样品编号']">
                <td>{{ sample['样品编号'] }}</td>
                <td>{{ sample['取样深度'] }}</td>
                <td>第 {{ sample['归层层序'] ?? '—' }} 层</td>
              </tr>
            </tbody>
          </table>
        </template>

        <template v-if="detailRow['冻结归层']">
          <h4 class="detail-title">终孔冻结归层</h4>
          <table class="data-table detail-table">
            <thead><tr><th>样品编号</th><th>取样深度(米)</th><th>归层层序</th></tr></thead>
            <tbody>
              <tr v-for="sample in detailRow['冻结归层']" :key="sample['样品编号']">
                <td>{{ sample['样品编号'] }}</td>
                <td>{{ sample['取样深度'] }}</td>
                <td>第 {{ sample['归层层序'] ?? '—' }} 层</td>
              </tr>
            </tbody>
          </table>
        </template>

        <template v-for="key in detailKeys(detailRow).filter((name) => !['待解错误', '快照', '冻结归层'].includes(name))" :key="key">
          <h4 class="detail-title">{{ key }}</h4>
          <pre class="detail-json">{{ JSON.stringify(detailRow[key], null, 2) }}</pre>
        </template>

        <div class="page-actions">
          <button class="btn primary" type="button" @click="detailRow = null">关闭</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const formAction = ref('')
const formRow = ref<EntryRow | null>(null)
const formValues = ref<Record<string, string>>({})
const detailRow = ref<EntryRow | null>(null)
const formActionFields = computed(() => meta.formActions?.[formAction.value] ?? [])

// 表格之外的核验明细字段：确认单的快照/待解错误、钻孔档案的终孔冻结归层。
function detailKeys(row: EntryRow): string[] {
  return ['待解错误', '快照', '冻结归层', '终孔孔深', '终孔确认单', '终孔申请']
    .filter((key) => row[key] !== undefined && !(Array.isArray(row[key]) && row[key].length === 0))
}

function openDetail(row: EntryRow) {
  detailRow.value = row
}
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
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
  const formFields = meta.formActions?.[action]
  if (formFields) {
    formAction.value = action
    formRow.value = row
    formValues.value = Object.fromEntries(formFields.map((field) => [field, '']))
    return
  }
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function submitFormAction() {
  if (!formRow.value || !formAction.value) return
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await applyAction(
      meta.key,
      Number(formRow.value.id),
      formAction.value,
      formValues.value,
    )
    if (!result.ok) throw new Error(result.message)
    formAction.value = ''
    formRow.value = null
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  } finally {
    creating.value = false
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
