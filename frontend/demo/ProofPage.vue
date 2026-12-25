<script setup>
import proof from './recorded/proof.json'

const all = Object.values(proof.tests).flat()
const sum = (key) => proof.levels.reduce((n, l) => n + l[key], 0)
const own = { values: sum('values'), silent: sum('silent') }
const total = proof.public.find((r) => r.name === 'All')
const share = (n, l) => `${Math.round((100 * n) / l.values)}%`
const whole = (n) => `${Math.round(n)}%`
const percent = (row, key) => (row === total ? `${row[key].toFixed(1)}%` : whole(row[key])) // exact in the last row, so that it adds up
const LAYOUTS = [['real', 'Laid out like real documents'], ['simple', 'Simple layout, one value per line']]
const FILE = { PDF: 'PDF', 'good scan': 'Good scan', 'typical scan': 'Typical scan', 'poor scan': 'Poor scan', 'phone photo': 'Phone photo', 'bad phone photo': 'Bad phone photo' }

const CHOICES = [
  ['Reading scans', 'Two free engines together', 'The new one finds and reads the lines, the old one reads them again. An earlier version did it the other way round: fine on my own samples, but only 6% right on pictures made by others.'],
  ['Letters from employers', 'Fixed rules', 'On 16 unseen letters the rules got 45 of 48 values, the best free language tool 26.'],
  ['Protected connection', 'NGINX', 'It ran the whole app over the post-quantum connection. Caddy did too, but uses more memory and cannot slow down password guessing by itself.'],
  ['The bank’s sign-in', 'OpenID Connect', 'The standard most sign-in servers speak. Tested with a certified server, not yet with the bank’s.'],
  ['Virus scan', 'ICAP', 'Lets the bank keep its own scanner. The test found that one server skips files over 5 MB and calls them clean. The app now notices and does not start.'],
  ['Hostile documents', 'A container without a network', 'Whatever a document does in there, it finds no key, no data and no way out.'],
  ['PDF forms', 'pypdf', 'Free for use in a bank. The best-known alternative has a licence that does not fit.'],
]

const GROUPS = {
  pipeline: 'Reading and filling in', reading: 'Scans, passports and hidden text', real_layouts: 'Real layouts, letters and phone photos', forms: 'The bank’s own form', api: 'Review, approval and export',
  security: 'Uploads, input and access', vault: 'Encryption, sign-in and audit log', controls: 'Bank sign-in, roles, virus scan, deletion, checkpoints', llm: 'Limits on a language model', tls_check: 'Connection check',
}
const NOT_PROVEN = [
  ['Real documents', 'The public ID documents have invented people and were placed into photos by computer. Real ones have laminate, holograms and reflections.'],
  ['Austrian Meldezettel and payslips', 'I found no public pictures of them. They are only tested with my own made-up ones.'],
  ['Handwriting', 'Not supported.'],
  ['The bank’s own questionnaire', 'A tool now prepares a Word or PDF form in minutes. It still needs the bank’s version.'],
  ['A language model', 'A very small real one ran through the app and found nothing useful. Bigger ones could not be downloaded here. It stays switched off.'],
  ['The bank’s own systems', 'Sign-in, virus scan and audit checkpoints work with real servers of the same kind. The bank’s own ones still have to be connected.'],
  ['An independent security review', 'Automatic tools found small problems, now fixed. A review by someone else is still needed before real customer data.'],
  ['Time saved', 'Nobody has measured it yet. The tab “Time it” does.'],
]
</script>

<template>
  <main class="wrap stack text-page">
    <header>
      <h1 class="display">On pictures made by others, {{ whole(total.auto + total.check) }} of the values were right</h1>
      <p class="lead">Every wrong or empty value was sent to a person. Measured on {{ proof.date }}, on {{ total.values }} values the service had never seen.</p>
    </header>

    <section class="card">
      <h2>Photographed ID documents</h2>
      <table>
        <thead><tr><th scope="col"></th><th scope="col">Right, filled in</th><th scope="col">Right, to check</th><th scope="col">Wrong or empty, warned</th><th scope="col">Wrong, no warning</th></tr></thead>
        <tbody>
          <tr v-for="r in proof.public" :key="r.name" :class="{ total: r === total }">
            <th scope="row">{{ r.name }}</th><td>{{ percent(r, 'auto') }}</td><td>{{ percent(r, 'check') }}</td><td>{{ percent(r, 'flagged') }}</td><td class="key">{{ whole(r.silent) }}</td>
          </tr>
        </tbody>
      </table>
      <p class="fine">Public test set DocXPand-25k by QuickSign, for non-commercial use: invented people and countries, placed into real photos. I improved the service on one part and used this other part once, at the end. Zero of {{ total.values }} is a good sign, not a guarantee: the true share can still be close to 1%.</p>
      <p class="fine">In {{ total.contradictions }} more cases the document contradicts itself. All were flagged.</p>
    </section>

    <section class="card">
      <h2>Finding the page in a phone photo</h2>
      <p>The service cut out the page correctly in {{ whole(proof.pages.found) }} of {{ proof.pages.frames }} real photos and chose a wrong area in {{ whole(proof.pages.wrong) }}. The rest it reads as they are.</p>
      <p>It works well on an empty, darker table. Between other papers it does not.</p>
      <p class="fine">Public test set SmartDoc 2015, CC BY 4.0.</p>
    </section>

    <section class="card">
      <h2>My own made-up documents</h2>
      <p class="own">All eight values of a customer from passport, Meldezettel and payslip. {{ own.silent }} of {{ own.values.toLocaleString('en') }} were wrong without a warning. These are easier, because I wrote both the rules and the samples.</p>
      <table>
        <thead><tr><th scope="col"></th><th scope="col">Right, filled in</th><th scope="col">Right, to check</th><th scope="col">Wrong or empty, warned</th><th scope="col">Wrong, no warning</th></tr></thead>
        <tbody v-for="[id, title] in LAYOUTS" :key="id">
          <tr class="group"><th colspan="5" scope="rowgroup">{{ title }}</th></tr>
          <tr v-for="l in proof.levels.filter((x) => x.layout === id)" :key="l.file">
            <th scope="row">{{ FILE[l.file] || l.file }}</th><td>{{ share(l.auto, l) }}</td><td>{{ share(l.check, l) }}</td><td>{{ share(l.flagged, l) }}</td><td class="key">{{ share(l.silent, l) }}</td>
          </tr>
        </tbody>
      </table>
      <p class="fine">{{ proof.levels[0].customers }} invented customers per row, eight values each, {{ Math.min(...proof.levels.map((l) => l.seconds)) }} to {{ Math.max(...proof.levels.map((l) => l.seconds)) }} seconds per customer. Split addresses and letters always go to a person, which explains most of “to check”.</p>
    </section>

    <section class="card">
      <h2>What was compared, what won</h2>
      <dl><template v-for="[what, winner, why] in CHOICES" :key="what"><dt>{{ what }}: {{ winner }}</dt><dd>{{ why }}</dd></template></dl>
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
thead th { font-size: 11px !important; line-height: 1.25; }
.total th, .total td { font-weight: 700; border-bottom: 0; }
.own { margin-bottom: var(--space-3); }
.group th { padding-top: var(--space-5); font-weight: 700 !important; }
tbody th { font-weight: 500; }
.key { font-weight: 700; color: var(--ok-ink); }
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
