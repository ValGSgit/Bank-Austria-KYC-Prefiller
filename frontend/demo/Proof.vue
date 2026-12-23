<script setup>
import proof from './recorded/proof.json'

const all = Object.values(proof.tests).flat()
const sum = (key) => proof.levels.reduce((n, l) => n + l[key], 0)
const values = sum('values'), silent = sum('silent'), wrong = sum('flagged') + silent
const share = (n, l) => `${((100 * n) / l.values).toFixed(1).replace('.0', '')}%`
const cap = (s) => s[0].toUpperCase() + s.slice(1)

const GROUPS = {
  pipeline: 'Reading and filling in', reading: 'Scans, passports and hidden text', api: 'Review, approval and export',
  security: 'Uploads, input and access', vault: 'Encryption, sign-in and audit log', llm: 'Limits on a language model', tls_check: 'Connection check',
}
const NOT_PROVEN = [
  ['Real documents', 'All documents are made up. Real passports, photos from phones and handwriting will be harder to read.'],
  ['The bank’s own questionnaire', 'The ten fields and the Word form are placeholders until the bank shares its version.'],
  ['A real language model', 'That layer was only tested against a stand-in. It is switched off by default, and the results here do not use it.'],
  ['Post-quantum connection from end to end', 'The records and the connection checker were tested. The full setup through the web server was not.'],
  ['An independent security review', 'Nobody outside the project has tested it. That has to happen before real customer data.'],
  ['Time saved', 'Not measured with bank staff yet.'],
]
</script>

<template>
  <main class="wrap stack text-page">
    <header>
      <h1 class="display">{{ silent }} of {{ values }} scanned values were wrong without a warning</h1>
      <p class="lead">{{ wrong }} values were wrong or empty. The service sent every one of them to a person. Measured on made-up documents on {{ proof.date }}.</p>
    </header>

    <section class="card">
      <h2>How well scans are read</h2>
      <table>
        <thead><tr><th scope="col">Scan quality</th><th v-for="l in proof.levels" :key="l.dpi" scope="col">{{ cap(l.quality) }}<br /><span>{{ l.dpi }} dpi</span></th></tr></thead>
        <tbody>
          <tr><th scope="row">Right, filled in</th><td v-for="l in proof.levels" :key="l.dpi">{{ share(l.auto, l) }}</td></tr>
          <tr><th scope="row">Right, person asked to check</th><td v-for="l in proof.levels" :key="l.dpi">{{ share(l.check, l) }}</td></tr>
          <tr><th scope="row">Wrong, person warned</th><td v-for="l in proof.levels" :key="l.dpi">{{ share(l.flagged, l) }}</td></tr>
          <tr class="key"><th scope="row">Wrong, no warning</th><td v-for="l in proof.levels" :key="l.dpi">{{ share(l.silent, l) }}</td></tr>
          <tr><th scope="row">Time per customer</th><td v-for="l in proof.levels" :key="l.dpi">{{ l.seconds }} s</td></tr>
        </tbody>
      </table>
      <p class="fine">{{ proof.levels[0].customers }} invented customers per quality level, three documents each, eight values per customer. {{ sum('wrong_names') }} of the {{ wrong }} wrong values are names, chosen to be hard: Žofia, Płatek, Yılmaz.</p>
    </section>

    <section class="card">
      <h2>{{ all.filter((t) => t.passed).length + proof.frontend.passed }} automated tests pass</h2>
      <p>{{ all.length }} test the service and {{ proof.frontend.passed + proof.frontend.failed }} test the screen. They run again on GitHub after every change. Open a group to see each one.</p>
      <details v-for="(tests, id) in proof.tests" :key="id">
        <summary><span>{{ GROUPS[id] || id }}</span><span class="count">{{ tests.filter((t) => t.passed).length }} of {{ tests.length }}</span></summary>
        <ul><li v-for="(t, i) in tests" :key="i">{{ t.passed ? '✓' : '✗' }} {{ t.name }}</li></ul>
      </details>
    </section>

    <section class="card">
      <h2>Is this page the real thing?</h2>
      <p>The screens under “Try it” are the app's own. The documents were read by the real service beforehand, because a web page like this one cannot run it.</p>
      <p>What you do next (edit, confirm, approve, download) follows a copy of the service's rules. {{ proof.requests }} requests were sent to both, and all answers matched.</p>
    </section>

    <section class="card">
      <h2>Not proven yet</h2>
      <dl><template v-for="[what, why] in NOT_PROVEN" :key="what"><dt>{{ what }}</dt><dd>{{ why }}</dd></template></dl>
    </section>
  </main>
</template>

<style scoped>
table { width: 100%; border-collapse: collapse; font-size: var(--text-md); margin-bottom: var(--space-4); }
th, td { padding: var(--space-3) var(--space-1); border-bottom: 1px solid var(--line-soft); text-align: right; vertical-align: top; }
th:first-child { text-align: left; font-weight: 500; padding-left: 0; }
thead th { font-size: var(--text-sm); font-weight: 600; }
thead span { white-space: nowrap; font-size: var(--text-xs); font-weight: 400; color: var(--muted); }
.key th, .key td { font-weight: 700; background: var(--ok-bg); color: var(--ok-ink); }
.key th:first-child { padding-left: var(--space-2); font-weight: 700; }
details { border-top: 1px solid var(--line-soft); }
section p + details { margin-top: var(--space-4); }
summary { min-height: 48px; display: flex; align-items: center; justify-content: space-between; gap: var(--space-3); cursor: pointer; font-size: var(--text-md); font-weight: 600; }
.count { color: var(--ok-ink); font-size: var(--text-sm); white-space: nowrap; }
details ul { margin: 0 0 var(--space-4); padding: 0; list-style: none; }
details li { font-size: var(--text-sm); color: var(--ink-2); overflow-wrap: anywhere; padding: 2px 0; }
dl { margin: 0; }
dt { font-size: var(--text-lg); font-weight: 600; }
dd { margin: var(--space-1) 0 var(--space-4); font-size: var(--text-lg); line-height: 1.5; color: var(--ink-2); }
</style>
