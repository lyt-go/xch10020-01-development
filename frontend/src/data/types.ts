/** 工作台的记录、分页结果与操作回执。 */

export type LayerSnapshot = {
  层序编号: number
  层底深度: number
  岩土名称: string
}

export type SampleLayerSnapshot = {
  样品编号: string
  取样深度: number | null
  归层层序: number | null
}

export type ConfirmationSnapshot = {
  分层版本: LayerSnapshot[]
  土样归层: SampleLayerSnapshot[]
}

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  // 分层确认单与终孔回写使用的结构化字段。
  快照?: ConfirmationSnapshot
  冻结归层?: SampleLayerSnapshot[]
  待解错误?: string[]
  // 其余业务字段为动态中文键，值类型不固定，用 unknown 避免递归联合导致实例化过深。
  [field: string]: unknown
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  // 需要额外录入字段的动作（如分层确认单的“修改草稿”），值为弹出表单的字段列表。
  formActions?: Record<string, string[]>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
