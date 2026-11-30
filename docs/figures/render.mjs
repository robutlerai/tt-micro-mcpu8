// render.mjs <out dir> <file.svg|file.html>...: renders each file to <out dir>/<name>.png at 2x in headless Chromium
// (Playwright), white background, cropped to the drawing.
import { chromium } from 'playwright'
import { readFileSync } from 'node:fs'
import { basename } from 'node:path'
const [out, ...files] = process.argv.slice(2)
const browser = await chromium.launch()
const page = await browser.newPage({ deviceScaleFactor: 2, viewport: { width: 2000, height: 1200 } })
for (const f of files) {
  const body = readFileSync(f, 'utf8')
  const html = f.endsWith('.svg') ? `<html><body style="margin:0;background:#fff"><div id="d" style="display:inline-block;padding:12px">${body}</div></body></html>` : body
  await page.setContent(html)
  await page.locator('#d').screenshot({ path: `${out}/${basename(f).replace(/\.(svg|html)$/, '.png')}` })
}
await browser.close()
