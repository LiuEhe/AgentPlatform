<script setup lang="ts">
import { money, type TaxPage } from './types'
const props = defineProps<{ result: TaxPage; tab: string }>()
const page = defineModel<number>({ required: true })
const name = (id: string) => props.result.summary.subjects.find(s => s.id === id)?.name
const sources = (ids: string[]) => ids.map(id => props.result.sources[id]).filter(Boolean).join('、')
</script>
<template>
  <div class="dd-card">
    <h2>{{ tab }} · 全部期间</h2>
    <p class="small muted">金额单位为元。明细保留未计入项，展开来源可查看原始行。</p>
    <p v-for="(m, i) in result.indicators" :key="i" class="small">
      {{ name(m.subject_id) }} · {{ m.start }} 至 {{ m.end }} · {{ m.label }} <b>{{ money(m.value) }}{{ m.unit }}</b>
      <span class="muted">{{ sources(m.evidence_ids) }}</span>
    </p>
    <p v-if="!result.total" class="muted">当前主体暂无{{ tab }}数据，请核实材料及所属期间。</p>
    <div v-else class="table-wrap">
      <table v-if="tab === '财税核验'">
        <thead><tr><th>主体及期间</th><th>申报金额</th><th>对照值</th><th>对照值 − 申报值</th><th>依据与提示</th></tr></thead>
        <tbody><tr v-for="(row, i) in result.items" :key="i">
          <td>{{ name(row.subject_id) }}<br>{{ row.period }}</td>
          <td>{{ row.label }}<br>{{ money(row.value) }}</td>
          <td>{{ row.other }}<br>{{ money(row.other_value) }}</td>
          <td>{{ money(row.difference) }}<span v-if="row.rate">（{{ row.rate }}%）</span></td>
          <td>{{ row.reason || (row.difference === '0.00' ? '金额一致' : '存在差额，请核对原件') }}
            <details><summary>核验来源</summary>{{ sources(row.evidence_ids) || '人工录入' }}</details></td>
        </tr></tbody>
      </table>
      <table v-else>
        <thead><tr><th>主体及所属期</th><th>{{ tab === '完税记录' ? '税种及凭证号' : '申报项目' }}</th>
          <th>{{ tab === '完税记录' ? '入退库日' : '表式及口径' }}</th><th>金额</th><th>状态与来源</th></tr></thead>
        <tbody><tr v-for="row in result.items" :key="row.id">
          <td>{{ row.name }}<br>{{ row.period || '所属期待核实' }}</td>
          <td>{{ row.kind }} {{ row.item }}<br>{{ row.number || (tab === '完税记录' ? '凭证号待核实' : '') }}</td>
          <td v-if="tab === '完税记录'">{{ row.booked || '日期待核实' }}</td>
          <td v-else>{{ row.form }} · {{ row.basis }} {{ row.corrected ? '更正申报' : '' }} {{ row.filed }}</td>
          <td>{{ money(row.amount) }}{{ row.unit === '%' ? '%' : '' }}</td>
          <td>{{ row.excluded || (tab === '完税记录' ? row.included ? '已计入' : '未计入' : '有效') }}
            <details><summary>{{ row.file_name }} · {{ row.locator }}</summary>{{ row.text }}</details></td>
        </tr></tbody>
      </table>
    </div>
    <div v-if="result.total > result.size" class="dd-actions">
      <button class="button" :disabled="page <= 1" @click="page--">上一页</button>
      第 {{ page }} 页 · 共 {{ result.total }} 条
      <button class="button" :disabled="page * result.size >= result.total" @click="page++">下一页</button>
    </div>
  </div>
</template>
