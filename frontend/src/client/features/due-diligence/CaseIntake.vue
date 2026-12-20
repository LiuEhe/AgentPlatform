<script setup lang="ts">
import { nextTick, reactive, ref } from 'vue'
import { ArrowRight, CircleAlert, FileText, Plus, X } from '@lucide/vue'
import { loans, materialAccept, materialError, materialLimits, type Intake } from './types'
const props = defineProps<{ initial?: Intake; disabled: boolean; save: (intake: Intake, files: File[]) => Promise<boolean> }>()
const emit = defineEmits<{ saved: [] }>()
const form = ref<HTMLFormElement>()
const intake = reactive<Intake>({ company_name: props.initial?.company_name ?? '', amount_wan: props.initial?.amount_wan ?? '', loan_type: loans[0], customer_manager: props.initial?.customer_manager ?? '' })
const errors = ref<Partial<Intake>>({})
const picker = ref<HTMLInputElement>()
const files = ref<File[]>([])
const fileErrors = ref<string[]>([])

function pickFiles(event: Event) {
  const input = event.target as HTMLInputElement
  const selected = Array.from(input.files ?? [])
  input.value = ''
  const problems: string[] = []
  const accepted = selected.filter(file => {
    const problem = materialError(file)
    if (problem) problems.push(`${file.name}：${problem}`)
    return !problem
  })
  const next = [...files.value, ...accepted]
  if (next.length > 64 || next.reduce((bytes, file) => bytes + file.size, 0) > 128 * 1024 ** 2) {
    problems.push('材料最多 64 件，合计不超过 128 MiB，请减少本次选择。')
  } else {
    files.value = next
  }
  fileErrors.value = problems
}

async function submit() {
  if (props.disabled) return
  const values = { company_name: intake.company_name.trim(), amount_wan: intake.amount_wan.trim(), loan_type: intake.loan_type, customer_manager: intake.customer_manager.trim() }
  const invalid: Partial<Intake> = {}
  if (values.company_name.length < 2 || values.company_name.length > 150) invalid.company_name = '请输入 2 至 150 字的客户名称。'
  if (!/^\d{1,4}(?:\.\d{1,2})?$/.test(values.amount_wan) || Number(values.amount_wan) <= 0 || Number(values.amount_wan) > 1000)
    invalid.amount_wan = '申请金额须大于 0 且不超过 1,000 万元，最多两位小数。'
  if (!values.loan_type) invalid.loan_type = '请选择贷款类型。'
  if (!values.customer_manager || values.customer_manager.length > 80) invalid.customer_manager = '请输入 1 至 80 字的客户经理姓名。'
  errors.value = invalid
  const first = Object.keys(invalid)[0]
  if (first) { await nextTick(); form.value?.querySelector<HTMLInputElement>('[name="' + first + '"]')?.focus(); return }
  if (await props.save(values, files.value)) { files.value = []; emit('saved') }
}
</script>
<template>
  <form ref="form" class="dd-intake" novalidate @submit.prevent="submit">
    <div class="dd-intake-layout">
      <section class="dd-card dd-form dd-intake-panel" aria-labelledby="dd-intake-title">
        <h2 id="dd-intake-title">申请方案</h2>
        <div class="dd-intake-fields">
          <div class="dd-intake-field">
            <label for="dd-company">客户名称 <span aria-hidden="true">*</span></label>
            <input id="dd-company" v-model="intake.company_name" name="company_name" placeholder="输入客户登记全称"
              :disabled="disabled" aria-required="true" :aria-invalid="!!errors.company_name"
              :aria-describedby="errors.company_name ? 'dd-company-error' : undefined" @input="delete errors.company_name" />
            <p v-if="errors.company_name" id="dd-company-error" class="field-error"><CircleAlert :size="14" aria-hidden="true" />{{ errors.company_name }}</p>
          </div>
          <div class="dd-intake-field">
            <label for="dd-amount">申请金额（万元） <span aria-hidden="true">*</span></label>
            <input id="dd-amount" v-model="intake.amount_wan" name="amount_wan" inputmode="decimal" placeholder="例如：50.00"
              :disabled="disabled" aria-required="true" :aria-invalid="!!errors.amount_wan"
              :aria-describedby="errors.amount_wan ? 'dd-amount-error' : undefined" @input="delete errors.amount_wan" />
            <p v-if="errors.amount_wan" id="dd-amount-error" class="field-error"><CircleAlert :size="14" aria-hidden="true" />{{ errors.amount_wan }}</p>
          </div>
          <fieldset class="dd-intake-field" :disabled="disabled" :aria-describedby="errors.loan_type ? 'dd-loan-error' : undefined">
            <legend>贷款类型 <span aria-hidden="true">*</span></legend>
            <div class="dd-loan-options">
              <label v-for="loan in loans" :key="loan">
                <input v-model="intake.loan_type" class="visually-hidden" name="loan_type" type="radio" :value="loan" required
                  :aria-invalid="!!errors.loan_type" @change="delete errors.loan_type" />
                <span>{{ loan }}</span>
              </label>
            </div>
            <p v-if="errors.loan_type" id="dd-loan-error" class="field-error"><CircleAlert :size="14" aria-hidden="true" />{{ errors.loan_type }}</p>
          </fieldset>
          <div class="dd-intake-field">
            <label for="dd-manager">客户经理 <span aria-hidden="true">*</span></label>
            <input id="dd-manager" v-model="intake.customer_manager" name="customer_manager" placeholder="输入客户经理姓名"
              :disabled="disabled" aria-required="true" :aria-invalid="!!errors.customer_manager"
              :aria-describedby="errors.customer_manager ? 'dd-manager-error' : undefined" @input="delete errors.customer_manager" />
            <p v-if="errors.customer_manager" id="dd-manager-error" class="field-error">{{ errors.customer_manager }}</p>
          </div>
        </div>
      </section>
      <section class="dd-card dd-intake-panel" aria-labelledby="dd-intake-files">
        <h2 id="dd-intake-files">调查材料</h2>
        <p id="dd-intake-formats" class="small muted">{{ materialLimits }} 可在建档后补传。</p>
        <ul v-if="files.length" class="dd-intake-files">
          <li v-for="(file, index) in files" :key="index">
            <FileText :size="16" aria-hidden="true" /><span>{{ file.name }}</span>
            <button class="icon-button" type="button" :aria-label="`移除 ${file.name}`" :disabled="disabled"
              @click="files.splice(index, 1)"><X :size="16" aria-hidden="true" /></button>
          </li>
        </ul>
        <button type="button" class="button dd-intake-picker" :disabled="disabled"
          aria-describedby="dd-intake-formats" @click="picker?.click()"><Plus :size="16" aria-hidden="true" />选择材料</button>
        <input ref="picker" type="file" multiple hidden :accept="materialAccept" :disabled="disabled" @change="pickFiles" />
        <ul v-if="fileErrors.length" class="field-error dd-intake-errors" role="alert">
          <li v-for="(error, index) in fileErrors" :key="index">{{ error }}</li>
        </ul>
      </section>
    </div>
    <div class="dd-intake-actions">
      <p v-if="files.length" class="muted small" role="status">已选择 {{ files.length }} 份材料，下一步上传</p>
      <button class="button button-primary" type="submit" :disabled="disabled">{{ initial ? '保存并继续' : '下一步' }}<ArrowRight :size="17" aria-hidden="true" /></button>
    </div>
  </form>
</template>
