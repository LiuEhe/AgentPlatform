<script setup lang="ts">
import type { Block } from './types'
import DraftPhoto from './DraftPhoto.vue'
const props = defineProps<{
  blocks: Block[]
  form: {
    id: string
    values: Record<string, string>
    disabled: boolean
    locked: Set<string>
    manual: Set<string>
    focus: (key: string) => void
    change: (key: string, value: string) => void
    photo: (key: string, file: File) => void
  }
}>()
function enter(key: string, event: Event) {
  if (!(event as InputEvent).isComposing) props.form.change(key, (event.target as HTMLTextAreaElement).value)
}
</script>
<template>
  <template v-for="(block, b) in blocks" :key="b">
    <table v-if="'table' in block" class="dd-bank-table">
      <colgroup>
        <col v-for="(w, i) in block.table.columns" :key="i" :style="{width: w / block.table.columns.reduce((a,b) => a+b, 0) * 100 + '%'}" />
      </colgroup>
      <tbody>
        <tr v-for="(row, r) in block.table.rows" :key="r" :data-row="r">
          <td v-for="(cell, c) in row" :key="c" :colspan="cell.width" :rowspan="cell.height">
            <DraftBlocks :blocks="cell.blocks" :form="form" />
          </td>
        </tr>
      </tbody>
    </table>
    <div v-else class="dd-bank-line">
      <template v-for="(part, i) in block.parts" :key="i">
        <span v-if="'text' in part">{{ part.text }}</span>
        <DraftPhoto v-else-if="part.kind === 'photo'" :id="form.id" :label="part.key" :value="form.values[part.key]"
          :disabled="form.disabled" @photo="file => form.photo(part.key, file)" @clear="form.change(part.key, '')" />
        <input v-else-if="part.kind === 'check'" type="checkbox" :checked="form.values[part.key] === '1'"
          :aria-label="part.key.replace('is_', '')" :disabled="form.disabled" @focus="form.focus(part.key)"
          @change="form.change(part.key, ($event.target as HTMLInputElement).checked ? '1' : '')" />
        <textarea v-else rows="1" maxlength="5000" :aria-label="part.key" :value="form.values[part.key] ?? ''"
          :class="{ 'dd-manual': form.manual.has(part.key) }" :disabled="form.disabled || form.locked.has(part.key)"
          @focus="form.focus(part.key)" @input="enter(part.key, $event)" @compositionend="enter(part.key, $event)"></textarea>
      </template>
    </div>
  </template>
</template>
