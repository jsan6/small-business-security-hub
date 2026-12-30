// "Show me how" on the checklist. In a real browser, on the built app:
// npm run build && npm run test:pages
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { CATALOGS } from '../../src/data/controls.ts'
import { HOW_TO, HOW_TO_CHECKED } from '../../src/data/howTo.ts'
import { startBrowser, startSite } from './browser.ts'

let browser: Awaited<ReturnType<typeof startBrowser>>
before(async () => {
  browser = await startBrowser()
})
after(() => browser?.stop())

for (const profile of ['personal', 'business'] as const) {
  test(`${profile}: every item shows its own steps, folded away until asked`, async () => {
    const site = await startSite()
    site.answers['/workspace'].profile = profile
    // One item of their own: there are no steps for it, so no button either.
    site.answers['/assessments'] = [{ id: 1, control_key: 'HR-01', title: 'Our own item', status: 'in_place',
      evidence_status: 'customer_reported', notes: null, assessed_at: '2026-12-29T12:00:00Z' }]
    const page = await browser.newPage()
    try {
      const { controls } = CATALOGS[profile]
      await page.open(site.url)
      await page.click(profile === 'personal' ? 'Checklist' : 'Security Assessments', 'aside')
      await page.shows('Our own item')
      assert.equal(await page.run('document.querySelectorAll("main details").length'), controls.length)
      const [first] = controls
      assert.equal((await page.text()).includes(HOW_TO[first.key].steps[0].text), false)

      for (const control of controls) {
        const shown = await page.run<string>(`(() => {
          const item = [...document.querySelectorAll('main li')].find((li) => li.innerText.includes(${JSON.stringify(control.title)}))
          item.querySelector('summary').click()
          return item.innerText
        })()`)
        for (const { text } of HOW_TO[control.key].steps) assert.ok(shown.includes(text), `${control.key}: ${text}`)
        assert.ok(shown.includes(`Steps last checked in ${HOW_TO_CHECKED}`))
      }
      const links = await page.run<string[][]>(`[...document.querySelectorAll('main details a')].map((a) => [a.target, a.rel])`)
      assert.ok(links.length >= controls.length)
      for (const link of links) assert.deepEqual(link, ['_blank', 'noopener noreferrer'])
    } finally {
      await page.close()
      site.stop()
    }
  })
}
