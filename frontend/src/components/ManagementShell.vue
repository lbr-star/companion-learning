<script setup lang="ts">
import AppShell from './AppShell.vue'
defineProps<{ title: string; description: string }>()
</script>

<template>
  <AppShell :title="title" :subtitle="description">
    <div class="manage-main">
      <header class="page-heading">
        <div><p class="eyebrow">教学基础管理</p><h2>{{ title }}</h2><p class="muted">{{ description }}</p></div>
        <slot name="actions" />
      </header>
      <slot />
    </div>
  </AppShell>
</template>

<style scoped>
.manage-main { width: 100%; }
.page-heading { display: flex; align-items: end; justify-content: space-between; gap: 25px; margin-bottom: 24px; }
.page-heading h2 { margin: 6px 0 8px; font-size: 26px; letter-spacing: -.035em; }
.page-heading .muted { margin: 0; line-height: 1.7; }
@media (max-width: 760px) { .page-heading { align-items: stretch; flex-direction: column; } }
</style>
