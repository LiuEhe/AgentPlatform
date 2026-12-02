<script setup lang="ts">
import { RouterLink } from 'vue-router'
import { ArrowRight, ArrowUp, ArrowUpRight, BookOpen, FileText, ListChecks, MessagesSquare, PanelsTopLeft } from '@lucide/vue'

const steps = [
  { icon: PanelsTopLeft, title: '选择智能体', description: '在目录中查看各个智能体的用途，进入适合当前任务的工作区。' },
  { icon: FileText, title: '说明任务', description: '说清要解决的问题和希望得到的结果，按需附上文档、表格等材料。' },
  { icon: ListChecks, title: '查看并完善结果', description: '核对关键信息，标出还需确认的事项，也可以补充要求，继续调整结果。' },
]

function showDetails() {
  document.getElementById('platform-details')?.scrollIntoView({
    behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
  })
}
</script>

<template>
  <div class="landing-page">
    <section class="landing-hero">
      <div class="hero-copy">
        <div class="eyebrow"><span class="eyebrow-rule"></span>AI 智能体工作平台</div>
        <h1>用智能体<br />推进<span>手头的任务</span></h1>
        <p>整理资料、起草文档或分析信息。为当前任务选择智能体，在工作区说明需求、查看结果并继续调整。</p>
        <div class="hero-actions">
          <RouterLink class="button button-primary" to="/agents">浏览智能体 <ArrowUpRight :size="18" aria-hidden="true" /></RouterLink>
          <button class="text-button" type="button" @click="showDetails">查看使用方式 <ArrowRight :size="17" aria-hidden="true" /></button>
        </div>
      </div>
      <div class="hero-art" aria-hidden="true">
        <div class="art-orbit"></div>
        <div class="art-small-note">任务示例</div>
        <div class="art-sheet sheet-back">
          <div class="art-sheet-label"><FileText :size="20" />任务结果</div>
          <div class="art-line long"></div><div class="art-line"></div><div class="art-line short"></div>
          <div class="art-proof"><BookOpen :size="17" />会议要点与待办清单</div>
        </div>
        <div class="art-sheet sheet-front">
          <div class="art-sheet-label"><MessagesSquare :size="20" />任务工作区</div>
          <div class="art-question">请整理会议纪要，<br />列出待办事项。</div>
          <div class="art-answer">已整理讨论要点，并按议题归纳待办。</div>
          <div class="art-compose"><span>补充任务要求…</span><ArrowUp :size="22" /></div>
        </div>
        <div class="art-tag"><ListChecks :size="16" />待确认负责人</div>
      </div>
    </section>
    <section id="platform-details" class="landing-values">
      <h2>如何使用</h2>
      <div class="value-grid">
        <article v-for="step in steps" :key="step.title">
          <component :is="step.icon" :size="25" :stroke-width="1.75" aria-hidden="true" />
          <h3>{{ step.title }}</h3><p>{{ step.description }}</p>
        </article>
      </div>
    </section>
  </div>
</template>
