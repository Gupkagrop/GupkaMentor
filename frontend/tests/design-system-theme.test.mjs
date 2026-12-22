import assert from 'node:assert/strict'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { after, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import vm from 'node:vm'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

const root = fileURLToPath(new URL('../', import.meta.url))
const srcDir = join(root, 'src')
const vite = await createServer({
  root,
  configFile: false,
  optimizeDeps: { noDiscovery: true },
  server: { middlewareMode: true, hmr: false },
})
after(() => vite.close())

function collectNonLandingCssFiles(dir) {
  const result = []
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry)
    if (entry === 'landing' && dir === srcDir) continue
    if (statSync(full).isDirectory()) result.push(...collectNonLandingCssFiles(full))
    else if (entry.endsWith('.css')) result.push(full)
  }
  return result
}

function stripMediaPrintBlocks(css) {
  let out = ''
  let index = 0
  while (index < css.length) {
    const start = css.indexOf('@media print', index)
    if (start === -1) {
      out += css.slice(index)
      break
    }
    out += css.slice(index, start)
    const braceStart = css.indexOf('{', start)
    if (braceStart === -1) break
    let depth = 0
    let end = braceStart
    for (; end < css.length; end += 1) {
      if (css[end] === '{') depth += 1
      else if (css[end] === '}') {
        depth -= 1
        if (depth === 0) {
          end += 1
          break
        }
      }
    }
    index = end
  }
  return out
}

test('Все 28 не-лендинговых CSS-файлов используют токены --gm-* без legacy-цветов вне @media print', () => {
  const cssFiles = collectNonLandingCssFiles(srcDir)
  assert.ok(cssFiles.length >= 25, `Expected >= 25 CSS files, got ${cssFiles.length}`)

  const forbiddenLegacyHexes = [
    '#4f46e5',
    '#4338ca',
    '#e0e7ff',
    '#eef2ff',
    '#c7d2fe',
    '#7165ff',
    '#1b1c21',
    '#f3f4f8',
    '#0f172a',
    '#1e293b',
    '#334155',
    '#475569',
    '#64748b',
    '#f8fafc',
    '#f1f5f9',
  ]

  for (const file of cssFiles) {
    const rel = relative(root, file).replaceAll('\\', '/')
    const css = stripMediaPrintBlocks(readFileSync(file, 'utf8')).toLowerCase()
    for (const hex of forbiddenLegacyHexes) {
      assert.ok(!css.includes(hex), `${rel}: legacy color ${hex} found outside @media print`)
    }
  }
})

test('theme.ts и /theme-init.js синхронизируют data-theme и theme-color через cookie gm_theme без localStorage', async () => {
  const { DARK_THEME_COLOR, LIGHT_THEME_COLOR, applyDocumentTheme, readThemeCookie } = await vite.ssrLoadModule('/src/theme.ts')
  assert.equal(readThemeCookie(''), 'light')
  assert.equal(readThemeCookie('gm_cookie_notice=1; gm_theme=dark'), 'dark')
  assert.equal(readThemeCookie('gm_theme=light; other=1'), 'light')
  assert.equal(readThemeCookie('gm_theme=invalid'), 'light')

  const attrs = new Map()
  const metaAttrs = new Map()
  const fakeDoc = {
    cookie: 'gm_theme=dark',
    documentElement: {
      setAttribute(name, value) {
        attrs.set(name, String(value))
      },
      getAttribute(name) {
        return attrs.get(name) ?? null
      },
    },
    querySelector(selector) {
      if (selector === 'meta[name="theme-color"]') {
        return {
          setAttribute(name, value) {
            metaAttrs.set(name, String(value))
          },
          getAttribute(name) {
            return metaAttrs.get(name) ?? null
          },
        }
      }
      return null
    },
  }

  applyDocumentTheme('dark', fakeDoc)
  assert.equal(attrs.get('data-theme'), 'dark')
  assert.equal(metaAttrs.get('content'), DARK_THEME_COLOR)

  applyDocumentTheme('light', fakeDoc)
  assert.equal(attrs.get('data-theme'), 'light')
  assert.equal(metaAttrs.get('content'), LIGHT_THEME_COLOR)

  const initScript = readFileSync(join(root, 'public', 'theme-init.js'), 'utf8')
  assert.ok(!initScript.includes('localStorage'), 'theme-init.js must not touch localStorage')
  fakeDoc.cookie = 'gm_cookie_notice=1; gm_theme=dark'
  vm.runInNewContext(initScript, { document: fakeDoc })
  assert.equal(attrs.get('data-theme'), 'dark')
  assert.equal(metaAttrs.get('content'), '#151513')
})

test('Help и LegalPage рендерят PublicFooter с пиксельной травой FooterGrassFringe и единым брендом GupkaMentor', async () => {
  const { Help } = await vite.ssrLoadModule('/src/Help.tsx')
  const { LegalPage } = await vite.ssrLoadModule('/src/Legal.tsx')
  const { AccountLayout } = await vite.ssrLoadModule('/src/AccountLayout.tsx')

  const faqHtml = renderToStaticMarkup(createElement(Help, {}))
  assert.match(faqHtml, /class="gm-public-footer"/)
  assert.match(faqHtml, /class="gm-footer-fringe gm-public-footer-fringe"/)
  assert.doesNotMatch(faqHtml, /AI PDLC-тренер/)

  const termsHtml = renderToStaticMarkup(createElement(LegalPage, { document: 'terms' }))
  assert.match(termsHtml, /class="gm-public-footer"/)
  assert.match(termsHtml, /class="gm-footer-fringe-svg"/)

  const authHtml = renderToStaticMarkup(createElement(AccountLayout, { title: 'Вход', children: null }))
  assert.match(authHtml, /class="intro-showcase-img"/)
  assert.match(authHtml, /stage-design\.webp/)
  assert.match(authHtml, /class="gm-theme-btn"/)
  assert.doesNotMatch(authHtml, /AI PDLC-тренер/)
})
