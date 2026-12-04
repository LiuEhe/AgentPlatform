<script setup lang="ts">
import { computed, ref, useTemplateRef } from 'vue'
import { ChevronLeft, ChevronRight, Columns3, Grid2X2, PanelsTopLeft } from '@lucide/vue'
import AgentDirectoryCard from './AgentDirectoryCard.vue'
import { featuredAgentId } from './agentEntries'
import type { DirectoryAgent } from './agentEntries'
import { useDirectoryCarousel } from './useDirectoryCarousel'

const props = defineProps<{ agents: readonly DirectoryAgent[]; loading: boolean; error: string }>()
const emit = defineEmits<{ retry: [] }>()

const mode = ref<'carousel' | 'grid'>('carousel')
const carousel = computed(() => mode.value === 'carousel')
const hasNavigation = computed(() => carousel.value && props.agents.length > 1)
const agentIds = computed(() => props.agents.map(agent => agent.agent_id))
const deck = useTemplateRef<HTMLElement>('deck')
const glow = useTemplateRef<HTMLElement>('glow')
const motion = useDirectoryCarousel(deck, glow, carousel, agentIds, featuredAgentId)
const { activeIndex } = motion
const formatPosition = (index: number) => String(index).padStart(2, '0')
</script>

<template>
  <section class="agent-directory" :data-mode="mode" aria-labelledby="directory-title">
    <header class="directory-intro">
      <div class="eyebrow"><PanelsTopLeft :size="17" aria-hidden="true" />智能体目录</div>
      <div class="directory-intro-row">
        <div>
          <h1 id="directory-title">找到适合这件事的智能体。</h1>
          <p>选择所需的智能体，进入工作区。</p>
        </div>
        <div v-if="agents.length > 1" class="directory-display-switch" role="group" aria-label="展示方式">
          <button type="button" data-view="carousel" :aria-pressed="carousel" aria-controls="directory-deck" @click="mode = 'carousel'">
            <Columns3 :size="17" aria-hidden="true" />轮播
          </button>
          <button type="button" data-view="grid" :aria-pressed="!carousel" aria-controls="directory-deck" @click="mode = 'grid'">
            <Grid2X2 :size="16" aria-hidden="true" />网格
          </button>
        </div>
      </div>
    </header>

    <p v-if="loading" class="directory-status" role="status">正在加载智能体…</p>
    <p v-else-if="error" class="directory-status" role="alert">
      {{ error }} <button class="text-button" type="button" @click="emit('retry')">重试</button>
    </p>
    <p v-else-if="!agents.length" class="directory-status">暂无可用智能体。</p>

    <div v-if="agents.length" class="directory-gallery">
      <div v-if="carousel" ref="glow" class="directory-gallery-glow" aria-hidden="true">
        <span v-for="agent in agents" :key="agent.agent_id" class="directory-glow" :data-artwork="agent.artwork.theme"></span>
      </div>
      <p v-if="hasNavigation" id="directory-keyboard-help" class="visually-hidden">使用左右方向键浏览卡片，按 Tab 选择工作区链接。</p>
      <ul
        id="directory-deck"
        ref="deck"
        class="directory-deck"
        aria-label="智能体列表"
        :aria-describedby="hasNavigation ? 'directory-keyboard-help' : undefined"
        :tabindex="hasNavigation ? 0 : undefined"
        @scroll.passive="motion.schedulePaint"
        @wheel.passive="motion.interrupt"
        @touchstart.passive="motion.interrupt"
        @pointerdown="motion.startPointer"
        @pointermove="motion.movePointer"
        @lostpointercapture="motion.finishPointer"
        @dragstart="motion.preventNativeDrag"
        @keydown="motion.onKeydown"
      >
        <li
          v-for="(agent, index) in agents"
          :key="agent.agent_id"
          class="directory-slide"
          :data-artwork="agent.artwork.theme"
          :data-current="carousel && index === activeIndex ? true : undefined"
          @click.capture="motion.onCardClick(index, $event)"
        >
          <AgentDirectoryCard :agent="agent" />
        </li>
      </ul>
    </div>

    <div v-if="hasNavigation" class="directory-controls" role="group" aria-label="轮播导航">
      <button type="button" class="directory-arrow" aria-label="上一张卡片" aria-controls="directory-deck" :aria-disabled="activeIndex === 0" @click="motion.moveBy(-1)">
        <ChevronLeft :size="21" aria-hidden="true" />
      </button>
      <div class="directory-indicators">
        <div class="directory-dots" role="group" aria-label="选择卡片">
          <button
            v-for="(agent, index) in agents"
            :key="agent.agent_id"
            class="directory-dot"
            type="button"
            :aria-label="`浏览${agent.name}`"
            :aria-current="index === activeIndex ? 'true' : undefined"
            @click="motion.moveTo(index)"
          ><span></span></button>
        </div>
        <span class="directory-position">{{ formatPosition(activeIndex + 1) }} / {{ formatPosition(agents.length) }}</span>
      </div>
      <button type="button" class="directory-arrow" aria-label="下一张卡片" aria-controls="directory-deck" :aria-disabled="activeIndex === agents.length - 1" @click="motion.moveBy(1)">
        <ChevronRight :size="21" aria-hidden="true" />
      </button>
    </div>
  </section>
</template>
