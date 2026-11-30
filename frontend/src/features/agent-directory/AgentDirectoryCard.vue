<script setup lang="ts">
import { ArrowUpRight } from '@lucide/vue'
import { RouterLink } from 'vue-router'
import type { DirectoryAgent } from './agentEntries'

defineProps<{ agent: DirectoryAgent }>()
</script>

<template>
  <RouterLink class="directory-card" :to="agent.to">
    <div class="directory-card-art" aria-hidden="true">
      <div class="directory-art-content">
        <span class="directory-art-caption">
          <component :is="agent.icon" :size="19" :stroke-width="1.65" />{{ agent.artwork.caption }}
        </span>
        <span class="directory-art-orbit"></span>
        <div class="directory-paper-stack">
          <div class="directory-paper directory-paper-back"><i></i><i></i><i></i></div>
          <div class="directory-paper directory-paper-front">
            <span class="directory-paper-title">
              <component :is="agent.icon" :size="17" :stroke-width="1.65" />{{ agent.artwork.heading }}
            </span>
            <span v-for="item in agent.artwork.items" :key="item" class="directory-paper-item"><i></i>{{ item }}</span>
            <span class="directory-paper-rule"></span>
          </div>
        </div>
      </div>
    </div>
    <div class="directory-card-copy">
      <div class="directory-card-heading"><h2>{{ agent.name }}</h2><span class="directory-card-kind">{{ agent.kind }}</span></div>
      <p>{{ agent.description }}</p>
      <ul class="directory-capabilities" aria-label="主要能力">
        <li v-for="tag in agent.tags" :key="tag">{{ tag }}</li>
      </ul>
      <span class="directory-card-action">{{ agent.action }}<ArrowUpRight :size="16" aria-hidden="true" /></span>
    </div>
  </RouterLink>
</template>
