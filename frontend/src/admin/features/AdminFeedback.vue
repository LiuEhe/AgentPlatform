<script setup lang="ts">
defineProps<{ busy: boolean; error: string; empty?: string; more?: boolean; busyText?: string }>()
defineEmits<{ retry: []; more: [] }>()
</script>

<template>
  <p v-if="busy" class="admin-feedback" role="status">{{ busyText || '正在读取…' }}</p>
  <div v-else-if="error" class="admin-feedback admin-feedback-error" role="alert">
    <p>{{ error }}</p><button type="button" class="button" @click="$emit('retry')">重试</button>
  </div>
  <p v-else-if="empty" class="admin-feedback">{{ empty }}</p>
  <div v-if="more && !error" class="admin-feedback">
    <button type="button" class="button" :disabled="busy" @click="$emit('more')">加载更多</button>
  </div>
</template>
