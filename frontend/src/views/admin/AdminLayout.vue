<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'
import { ArrowUpRight, Menu } from '@lucide/vue'
import PlatformBrand from '../../components/PlatformBrand.vue'
import ThemeSwitcher from '../../components/ThemeSwitcher.vue'
import AccountMenu from '../../features/auth/AccountMenu.vue'
import { useAuth } from '../../features/auth/useAuth'
import { adminSections, hasPermission } from '../../features/admin/permissions'
import '../../features/admin/admin.css'

const auth = useAuth()
const route = useRoute()
const links = computed(() => adminSections.filter(section => hasPermission(auth.permissions.value, section.permission)))
const groups = computed(() => [
  { label: '运营', links: links.value.filter(link => ['admin-overview', 'admin-invocations', 'admin-agents'].includes(link.name)) },
  { label: '账号与权限', links: links.value.filter(link => ['admin-users', 'admin-sync', 'admin-roles'].includes(link.name)) },
  { label: '审计', links: links.value.filter(link => link.name === 'admin-audit') },
].filter(group => group.links.length))
const navOpen = ref(false)
const navButton = ref<HTMLButtonElement>()
const navigation = ref<HTMLElement>()
watch(() => route.path, () => { navOpen.value = false })
function dismissNavigation() {
  if (!navOpen.value) return
  navOpen.value = false
  navButton.value?.focus()
}
async function toggleNavigation() {
  if (navOpen.value) { dismissNavigation(); return }
  navOpen.value = true
  await nextTick()
  navigation.value?.querySelector('a')?.focus()
}
</script>

<template>
  <div class="admin-shell" @keydown.esc="dismissNavigation">
    <header class="admin-header">
      <div class="admin-header-start">
        <button ref="navButton" class="icon-button admin-mobile-toggle" type="button" aria-label="管理导航" aria-controls="admin-nav" :aria-expanded="navOpen" @click="toggleNavigation"><Menu :size="20" aria-hidden="true" /></button>
        <PlatformBrand /><span class="admin-area-label">管理端</span>
      </div>
      <div class="header-actions">
        <RouterLink class="admin-return-top" to="/agents">返回智能体 <ArrowUpRight :size="15" aria-hidden="true" /></RouterLink>
        <ThemeSwitcher /><AccountMenu />
      </div>
    </header>
    <div class="admin-body">
      <nav id="admin-nav" ref="navigation" class="admin-nav" :class="{ 'admin-nav-open': navOpen }" aria-label="管理导航">
        <div v-for="group in groups" :key="group.label" class="admin-nav-group">
          <p>{{ group.label }}</p>
          <RouterLink v-for="link in group.links" :key="link.name" :to="link.path" :class="{ 'router-link-active': route.path.startsWith(link.path + '/') }" @click="navOpen = false">
            <component :is="link.icon" :size="17" :stroke-width="1.7" aria-hidden="true" />
            {{ link.label }}
          </RouterLink>
        </div>
        <RouterLink class="admin-return-mobile" to="/agents">返回智能体 <ArrowUpRight :size="15" aria-hidden="true" /></RouterLink>
      </nav>
      <div class="admin-main">
        <RouterView v-slot="{ Component }"><component :is="Component" :key="route.path" /></RouterView>
      </div>
    </div>
  </div>
</template>
