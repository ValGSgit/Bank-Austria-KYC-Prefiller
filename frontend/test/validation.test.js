import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { checkFiles, checkFormat } from '../src/validation.js'

const cases = JSON.parse(readFileSync(new URL('../../shared/validation_cases.json', import.meta.url)))

for (const c of cases) {
  test(`${c.format}: ${JSON.stringify(c.input)} is ${c.ok ? 'accepted' : 'refused'}, like in the API`, () => {
    assert.equal(checkFormat(c, c.input) === '', c.ok)
  })
}

const PDF = '%PDF-1.7 content'
const LIMITS = { max_files: 2, max_file_bytes: 100, max_request_bytes: 150 }
const problems = async (...files) => (await checkFiles(files, LIMITS)).map((r) => r.problem)

test('files are judged by content, size, count and total', async () => {
  assert.deepEqual(await problems(new File([PDF], 'a.pdf')), [''])
  assert.match((await problems(new File([PDF], 'a.txt')))[0], /\.pdf/)
  assert.deepEqual(await problems(new File([new Uint8Array([0xff, 0xd8, 0xff, 0xe0])], 'a.JPEG')), [''])
  assert.match((await problems(new File([new Uint8Array([0xff, 0xd8, 0xff, 0xe0])], 'a.pdf')))[0], /JPEG/)
  assert.match((await problems(new File(['MZ'], 'a.pdf')))[0], /Not a supported/)
  assert.match((await problems(new File([], 'a.pdf')))[0], /empty/)
  assert.match((await problems(new File([PDF + 'x'.repeat(200)], 'a.pdf')))[0], /Larger/)
  assert.match((await problems(...['a', 'b', 'c'].map((n) => new File([PDF], `${n}.pdf`))))[2], /Only 2/)
  assert.match((await problems(...['a', 'b'].map((n) => new File([PDF + 'x'.repeat(70)], `${n}.pdf`))))[0], /together/)
})
