<template>
  <header class="topbar">
    <div class="wrap topbar-inner">
      <nav aria-label="Breadcrumb" class="crumbs">
        <span class="logo" aria-hidden="true">KP</span>
        <span class="product">KYC Pre-fill</span>
        <span class="sep">/</span>
        <RouterLink to="/">Cases</RouterLink>
        <template v-if="$route.params.id">
          <span class="sep">/</span>
          <span class="mono">{{ $route.params.id }}</span>
        </template>
      </nav>
      <span class="muted reviewer">Reviewer: Sample User</span>
    </div>
  </header>
  <RouterView />
</template>

<style scoped>
.topbar { background: #fff; border-bottom: 1px solid var(--line); }
.topbar-inner { padding-top: 12px; padding-bottom: 12px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 16px; }
.crumbs { display: flex; align-items: center; gap: 10px; font-size: 14px; }
.crumbs a { text-decoration: none; font-weight: 500; }
.logo { width: 32px; height: 32px; border-radius: 8px; background: var(--ink); color: #fff; display: flex; align-items: center; justify-content: center; font-weight: 700; font-size: 12px; }
.product { font-weight: 600; font-size: 15px; }
.sep { color: #6b7280; }
.reviewer { font-size: 13px; }
</style>
