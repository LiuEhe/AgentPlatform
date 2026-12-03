<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'
import { ArrowUpRight } from '@lucide/vue'
import PlatformBrand from './components/PlatformBrand.vue'
import ThemeSwitcher from './components/ThemeSwitcher.vue'
import AccountMenu from './features/auth/AccountMenu.vue'
import LoginStatusPanel from './features/auth/LoginStatusPanel.vue'
import { useAuth } from './features/auth/useAuth'
import { hasPermission } from './features/admin/permissions'

const route = useRoute()
const auth = useAuth()
const isAuthPage = computed(() => ['login', 'register'].includes(String(route.name)))
const isAdmin = computed(() => Boolean(route.meta.admin))
const identityReady = computed(() => ['authenticated', 'password-required'].includes(auth.phase.value))
const privateAllowed = computed(() => !route.meta.private || (identityReady.value &&
  (auth.phase.value !== 'password-required' || route.name === 'password') &&
  (!isAdmin.value || (route.meta.permission !== undefined && hasPermission(auth.permissions.value, route.meta.permission)))))
const isConversation = computed(() => Boolean(route.meta.conversationWorkspace))
const showVerification = computed(() => Boolean(route.meta.private && !privateAllowed.value))
const checkingIdentity = computed(() => ['unknown', 'checking'].includes(auth.phase.value))
const isPublic = computed(() => ['agent-home', 'agent-plaza'].includes(String(route.name)))
</script>

<template>
  <div class="app-shell" :class="{ 'conversation-shell': isConversation }">
    <header v-if="(!isConversation && !isAdmin) || showVerification" class="platform-header">
      <PlatformBrand />
      <nav v-if="!isAuthPage && !showVerification" class="site-nav" aria-label="网站导航">
        <RouterLink to="/" exact-active-class="active">首页</RouterLink>
        <RouterLink to="/agents" active-class="active">智能体</RouterLink>
      </nav>
      <div class="header-actions">
        <ThemeSwitcher />
        <AccountMenu v-if="!isAuthPage && !showVerification && (identityReady || auth.phase.value === 'anonymous')" />
      </div>
    </header>

    <main class="main-content">
      <RouterView v-slot="{ Component }">
        <div v-if="auth.user.value" :key="auth.epoch.value" v-show="route.meta.private && privateAllowed" :inert="!route.meta.private || !privateAllowed" class="route-content private-content">
          <KeepAlive include="AgentConversationView"><component :is="Component" v-if="route.meta.private && !isAdmin" :key="route.meta.conversationWorkspace" /></KeepAlive>
          <component :is="Component" v-if="isAdmin && privateAllowed" />
        </div>
        <component :is="Component" v-if="!route.meta.private" />
        <LoginStatusPanel v-if="showVerification" :checking="checkingIdentity" @retry="auth.revalidate()" />
      </RouterView>
    </main>

    <footer v-if="isAuthPage" class="auth-support"><div><b>01</b><strong>井然有序</strong><p>让想法与材料，有自己的位置。</p></div><div><b>02</b><strong>连贯自然</strong><p>保留思考的脉络，接续每一次工作。</p></div><div><b>03</b><strong>灵活开放</strong><p>按需选择能力，适应不同的工作方式。</p></div><small>AgentPlatform</small></footer>
    <p v-if="!auth.storageAvailable.value" class="auth-storage-note" role="status">浏览器存储不可用，退出后请关闭其他已打开的平台标签页。</p>
    <div v-if="auth.phase.value === 'logout-pending'" class="auth-profile" role="alert"><p>退出结果尚未确认，私有内容已清除。请重试退出，或重新输入账号密码登录。</p><button class="button" @click="auth.logout()">重试退出</button></div>

    <footer v-if="isPublic" class="site-footer">
      <PlatformBrand />
      <p>让每一项工作，找到合适的智能体。</p>
      <RouterLink to="/agents">探索智能体 <ArrowUpRight :size="15" aria-hidden="true" /></RouterLink>
    </footer>
  </div>
</template>
