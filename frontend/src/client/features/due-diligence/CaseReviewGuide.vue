<script setup lang="ts">
import { computed } from 'vue'
import { materialRelation, type ReviewItem } from './reviewChecklist'
import { fieldLabel, type Material } from './types'

const props = defineProps<{ item: ReviewItem; materials: Material[]; disabled: boolean; title?: string }>()
const emit = defineEmits<{ preview: [id: string]; classify: [id: string]; supplement: [] }>()
const relatedUploads = computed(() => props.materials.flatMap(material => {
  const relation = material.included && materialRelation(props.item, material)
  return relation ? [{ material, relation }] : []
}))
const messages = computed(() => {
  const { group, guide, issues } = props.item
  const relevant = group ? issues.filter(issue => !issue.field_key && (!guide || issue.code !== group)) : issues
  return [...new Set(relevant.map(issue => issue.message))]
})
</script>

<template>
  <section class="dd-card">
    <h2>{{ title ?? item.title }}</h2>
    <p v-for="message in messages" :key="message" class="muted small">{{ message }}</p>
    <template v-if="item.guide">
      <p class="muted small">本项用于正式报告，可以后续补齐。</p>
      <dl class="dd-guide">
        <div><dt>{{ relatedUploads.length ? '可用材料' : '可补充文件' }}</dt><dd>{{ item.guide.documents }}</dd></div>
        <div><dt>文件应包含</dt><dd>{{ item.guide.contents }}</dd></div>
        <div v-if="item.guide.fields?.length"><dt>可覆盖字段</dt><dd>{{ item.guide.fields.map(fieldLabel).join('、') }}</dd></div>
      </dl>
    </template>
    <p v-if="item.fields.length" class="muted small">缺少证据的字段 · {{ item.fields.map(fieldLabel).join('、') }}</p>
    <div v-if="relatedUploads.length" class="dd-guide-materials">
      <strong>相关原件</strong>
      <div v-for="{ material, relation } in relatedUploads" :key="material.id" class="dd-card-title">
        <span>{{ material.file_name }}<small v-if="relation === 'suggested'" class="muted"> · 文件名可能匹配</small></span>
        <div class="dd-actions">
          <button class="text-button" type="button" :aria-label="`查看原件：${material.file_name}`" @click="emit('preview', material.id)">查看原件</button>
          <button v-if="relation === 'suggested'" class="text-button" type="button" :disabled="disabled"
            :aria-label="`确认${material.file_name}的分类`" @click="emit('classify', material.id)">确认分类</button>
        </div>
      </div>
    </div>
    <div v-if="item.guide || item.fields.length" class="dd-actions">
      <button class="button" :class="{ 'button-primary': !relatedUploads.length }" type="button" :disabled="disabled" @click="emit('supplement')">补充材料</button>
    </div>
  </section>
</template>
