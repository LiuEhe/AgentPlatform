<script setup lang="ts">
import { computed, ref } from 'vue'
import type { CaseView } from '../types'
import CaseDialog from '../CaseDialog.vue'
import MaterialPreview from '../MaterialPreview.vue'
import type { Cell, SaveFinance } from './types'

const props = defineProps<{ scope: string; cell: Cell; save: SaveFinance; record: CaseView; disabled: boolean }>()
const emit = defineEmits<{ close: [] }>()
const sources = computed(() => props.record.evidence.filter(e => props.cell.evidence_ids.includes(e.evidence_id)))
const preview = ref('')
const material = computed(() => props.record.materials.find(m => m.id === preview.value))
const error = ref('')
const busy = ref(false)
function wan(amount: string) {
  if (!amount || amount.endsWith('万元')) return amount.replace('万元', '')
  const [integer, fraction = ''] = amount.replace('元', '').replace('-', '').split('.')
  const digits = integer!.padStart(5, '0')
  const tail = (digits.slice(-4) + fraction).replace(/0+$/, '')
  return (amount.startsWith('-') ? '-' : '') + digits.slice(0, -4) + (tail ? '.' + tail : '')
}
const amount = ref(wan(props.cell.value))
async function submit(operation: 'set' | 'clear' | 'reset') {
  if (operation === 'set' && !/^-?(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,4})?$/.test(amount.value)) {
    error.value = '请按万元填写数字，最多保留四位小数。'
    return
  }
  busy.value = true
  const { label, period, statement } = props.cell
  const ok = await props.save({ finance_edits: [{ scope: props.scope, label, period, statement, operation,
    value: operation === 'set' ? amount.value : undefined }] })
  busy.value = false
  if (ok) emit('close')
  else error.value = '未能保存。已保留输入，请核对案件修订和保存提示。'
}
</script>
<template>
  <CaseDialog :title="cell.period + ' · ' + cell.label" @close="!busy && emit('close')">
    <div class="dd-stack">
      <p>{{ cell.statement }} · {{ scope.split(':')[0] }} · {{ cell.origin }}　自动值 {{ cell.automatic || '—' }}</p>
      <div v-for="source in sources" :key="source.evidence_id" class="dd-notice">
        <strong>{{ source.value }}</strong>　{{ source.file_name }} · {{ source.locator }}
        <p>{{ source.text }}</p>
        <button class="text-button" @click="amount = wan(source.value ?? '')">填入此值</button>　
        <button class="text-button" @click="preview = source.material_id">查看原件</button>
      </div>
      <MaterialPreview v-if="material" :material="material" :case-id="record.id" />
      <label class="field">采用值（万元）<input v-model.trim="amount" inputmode="decimal" :disabled="busy || disabled" /></label>
      <p v-if="error" role="alert" class="field-error">{{ error }}</p>
      <div class="dd-actions">
        <button class="button" :disabled="busy || disabled" @click="submit('reset')">恢复自动值</button>
        <button class="button" :disabled="busy || disabled" @click="submit('clear')">清空</button>
        <button class="button button-primary" :disabled="busy || disabled" @click="submit('set')">保存并复算</button>
      </div>
    </div>
  </CaseDialog>
</template>
