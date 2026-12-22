import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { after, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('..', import.meta.url))
const vite = await createServer({ root, configFile: false, server: { middlewareMode: true, hmr: false } })
after(() => vite.close())

test('Правовые страницы показывают актуальную редакцию и ссылку к регистрации', async () => {
  const {
    LegalPage,
    PILOT_DOCUMENT_VERSION,
    DEFAULT_OPERATOR_NAME,
    DEFAULT_OPERATOR_CONTACT,
    legalDocuments,
    resolvePilotOperator,
  } = await vite.ssrLoadModule('/src/Legal.tsx')
  assert.equal(PILOT_DOCUMENT_VERSION, '2026-12')
  assert.equal(legalDocuments.terms.sections.length, 4)
  assert.equal(legalDocuments.privacy.sections.length, 4)
  assert.equal(legalDocuments.consent.sections.length, 2)
  assert.equal(legalDocuments.cookies.paragraphs.length, 2)
  assert.match(legalDocuments.terms.paragraphs.join(' '), /152-ФЗ/)
  assert.match(legalDocuments.privacy.paragraphs.join(' '), /LLM API/)
  assert.match(legalDocuments.cookies.paragraphs.join(' '), /gm_cookie_notice/)
  const html = renderToStaticMarkup(createElement(LegalPage, { document: 'consent' }))
  assert.match(html, /Действующая редакция GupkaMentor/)
  assert.match(html, /Редакция 2026-12/)
  assert.ok(!html.includes('Проект документа для утверждения перед публичным запуском'))
  assert.ok(html.includes(DEFAULT_OPERATOR_NAME))
  assert.ok(html.includes(DEFAULT_OPERATOR_CONTACT))
  assert.match(html, /href="\/register"[^>]*>К регистрации/)
  assert.match(html, /href="\/consent"[^>]*>Согласие/)

  assert.deepEqual(resolvePilotOperator({ VITE_OPERATOR_NAME: '  ', VITE_OPERATOR_CONTACT: '' }), {
    name: DEFAULT_OPERATOR_NAME,
    contact: DEFAULT_OPERATOR_CONTACT,
  })
  assert.deepEqual(
    resolvePilotOperator({
      VITE_OPERATOR_NAME: '  Команда продукта  ',
      VITE_OPERATOR_CONTACT: ' support@example.com ',
    }),
    { name: 'Команда продукта', contact: 'support@example.com' },
  )
})

test('LegalPage безопасно экранирует кастомные контакты оператора от HTML/XSS', async () => {
  const { LegalPage } = await vite.ssrLoadModule('/src/Legal.tsx')
  const html = renderToStaticMarkup(
    createElement(LegalPage, {
      document: 'privacy',
      operator: {
        name: '<script>alert(1)</script>GupkaMentor',
        contact: '"onerror="alert(2) mail@example.com',
      },
    }),
  )
  assert.ok(!html.includes('<script>'))
  assert.ok(html.includes('&lt;script&gt;alert(1)&lt;/script&gt;GupkaMentor'))
  assert.ok(html.includes('mail@example.com'))
})

test('AccountAvatar принимает только data:image/png|jpeg|webp;base64 и отклоняет https/javascript/svg', async () => {
  const { AccountAvatar } = await vite.ssrLoadModule('/src/AccountSettingsModal.tsx')

  for (const unsafeUrl of [
    'https://evil.example/avatar.png',
    'javascript:alert(1)',
    'data:image/svg+xml;base64,PHN2ZyBvbmxvYWQ9ImFsZXJ0KDEpIj48L3N2Zz4=',
  ]) {
    const html = renderToStaticMarkup(
      createElement(AccountAvatar, { name: 'Иван', email: 'ivan@urfu.ru', avatarUrl: unsafeUrl }),
    )
    assert.ok(!html.includes('<img'), `Expected no <img> for ${unsafeUrl}, got ${html}`)
    assert.ok(html.includes('>И<'))
  }

  for (const safeUrl of [
    'data:image/png;base64,iVBORw0KGgo=',
    'data:image/jpeg;base64,/9j/4AAQ',
    'data:image/webp;base64,UklGRg==',
  ]) {
    const html = renderToStaticMarkup(
      createElement(AccountAvatar, { name: 'Иван', email: 'ivan@urfu.ru', avatarUrl: safeUrl }),
    )
    assert.ok(html.includes(`<img src="${safeUrl}"`), `Expected <img> for ${safeUrl}`)
  }
})

test('Восстановление пароля показывает краткую подсказку, одно действие помощи и правовые ссылки', async () => {
  const { PasswordReset } = await vite.ssrLoadModule('/src/PasswordReset.tsx')
  const html = renderToStaticMarkup(createElement(PasswordReset, { initialEmail: '', onBack: () => {} }))
  assert.match(html, /Код отправляется только на подтверждённый адрес почты и действует 10 минут\./)
  assert.match(html, /href="\/faq#faq-access"[^>]*>Не пришёл код\?/)
  assert.ok(!html.includes('Помощь с доступом'))
  assert.ok(!html.includes('справка по сервису — /faq'))
  assert.match(html, /Вернуться ко входу/)
  assert.match(html, /aria-label="Правовые документы"/)
})

test('Help, LegalPage, Registration и NotificationsList используют единую шапку, SVG-иконки и ссылки возврата', async () => {
  const [{ Help }, { LegalPage }, { Registration }, { NotificationsList }, { ProjectExportView }, { AdminPanelView }] =
    await Promise.all([
      vite.ssrLoadModule('/src/Help.tsx'),
      vite.ssrLoadModule('/src/Legal.tsx'),
      vite.ssrLoadModule('/src/Registration.tsx'),
      vite.ssrLoadModule('/src/Notifications.tsx'),
      vite.ssrLoadModule('/src/ProjectExport.tsx'),
      vite.ssrLoadModule('/src/Admin.tsx'),
    ])

  const helpHtml = renderToStaticMarkup(createElement(Help))
  assert.match(helpHtml, /class="project-header"/)
  assert.match(helpHtml, /class="support-back-link"/)
  assert.match(helpHtml, /class="faq-chevron"[^>]*aria-hidden="true"/)
  assert.match(helpHtml, /aria-current="page"[^>]*>FAQ</)

  const legalHtml = renderToStaticMarkup(createElement(LegalPage, { document: 'privacy' }))
  assert.match(legalHtml, /class="project-header"/)
  assert.match(legalHtml, /class="support-back-link"/)
  assert.match(legalHtml, /aria-current="page"[^>]*>Конфиденциальность</)

  const regHtml = renderToStaticMarkup(createElement(Registration, { profile: null, onComplete: () => {} }))
  assert.ok(!regHtml.includes('id="invite_code"'))
  assert.ok(!regHtml.includes('Код приглашения'))
  assert.match(regHtml, /class="external-link-icon"/)

  const notifHtml = renderToStaticMarkup(createElement(NotificationsList, { items: [], offset: 0 }))
  assert.match(notifHtml, /class="project-header"/)
  assert.match(notifHtml, /class="support-back-link"/)
  assert.match(notifHtml, /Перейти к проектам/)

  const exportHtml = renderToStaticMarkup(
    createElement(ProjectExportView, { project: { id: 'p1', title: 'Тест', description: '' }, exportData: null }),
  )
  assert.match(exportHtml, /class="project-header"/)
  assert.match(exportHtml, /class="project-action-row export-actions"/)
  assert.match(exportHtml, /class="support-back-link"/)

  const adminHtml = renderToStaticMarkup(createElement(AdminPanelView, { accounts: [] }))
  assert.match(adminHtml, /class="project-header"/)
  assert.match(adminHtml, /class="support-back-link"/)
})

function findExternalHttpUrls(text) {
  const allowedPrefixes = [
    'https://schema.org',
    'http://www.sitemaps.org/schemas/sitemap/0.9',
    'http://www.w3.org/2000/svg',
  ]
  const matches = text.match(/https?:\/\/[^\s"'<>`\\)]+/g) ?? []
  return matches.filter(url => !allowedPrefixes.some(prefix => url.startsWith(prefix)))
}

test('index.html содержит корректные метаданные, OpenGraph ru_RU, локальные иконки, JSON-LD WebApplication и 0 внешних CDN', () => {
  const html = readFileSync(join(root, 'index.html'), 'utf8')
  assert.match(html, /<html lang="ru">/)
  assert.match(html, /<meta name="color-scheme" content="light dark" \/>/)
  assert.match(html, /<meta name="theme-color" content="#f5f5f2" \/>/)
  assert.match(html, /<script src="\/theme-init\.js"><\/script>/)
  assert.match(
    html,
    /<title>GupkaMentor — AI-наставник продуктовой разработки<\/title>/,
  )
  assert.match(html, /<meta\s+name="description"/)
  assert.match(html, /<meta name="robots" content="index, follow" \/>/)
  assert.match(html, /<meta property="og:type" content="website" \/>/)
  assert.match(html, /<meta property="og:locale" content="ru_RU" \/>/)
  assert.match(html, /<meta property="og:site_name" content="GupkaMentor" \/>/)
  assert.match(html, /<meta property="og:title"/)
  assert.match(html, /<meta\s+property="og:description"/)
  assert.match(html, /<meta property="og:image" content="\/og-cover\.png" \/>/)
  assert.match(html, /<meta property="og:image:width" content="1200" \/>/)
  assert.match(html, /<meta property="og:image:height" content="630" \/>/)
  assert.match(html, /<meta name="twitter:card" content="summary_large_image" \/>/)
  assert.match(html, /<link rel="icon" type="image\/svg\+xml" href="\/favicon\.svg" \/>/)
  assert.match(html, /<link rel="icon" href="\/favicon\.ico" sizes="32x32" \/>/)
  assert.match(html, /<link rel="apple-touch-icon" href="\/apple-touch-icon\.png" \/>/)
  assert.match(html, /<link rel="manifest" href="\/manifest\.webmanifest" \/>/)
  assert.match(html, /<link rel="canonical" href="\/" \/>/)
  assert.match(html, /<meta property="og:url" content="\/" \/>/)

  const ldMatch = html.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/)
  assert.ok(ldMatch, 'Отсутствует JSON-LD')
  const schema = JSON.parse(ldMatch[1])
  assert.equal(schema['@type'], 'WebApplication')
  assert.equal(schema.inLanguage, 'ru')
  assert.equal(schema.name, 'GupkaMentor')
  assert.equal(schema.isAccessibleForFree, true)

  assert.deepEqual(findExternalHttpUrls(html), [])
})

test('seo.ts формирует index/canonical для публичных страниц, noindex для приватных и скрывает токен invite', async () => {
  const { PUBLIC_SITEMAP_PATHS, applyDocumentSeo, resolveRouteSeo } = await vite.ssrLoadModule('/src/seo.ts')

  const publicRoutes = [
    [{ name: 'home' }, '/'],
    [{ name: 'login' }, '/login'],
    [{ name: 'register' }, '/register'],
    [{ name: 'help' }, '/faq'],
    [{ name: 'legal', document: 'terms' }, '/terms'],
    [{ name: 'legal', document: 'privacy' }, '/privacy'],
    [{ name: 'legal', document: 'consent' }, '/consent'],
    [{ name: 'legal', document: 'cookies' }, '/cookies'],
  ]
  assert.deepEqual(
    PUBLIC_SITEMAP_PATHS,
    publicRoutes.map(([, p]) => p),
  )

  const seenTitles = new Set()
  const seenDescriptions = new Set()
  for (const [route, expectedPath] of publicRoutes) {
    const meta = resolveRouteSeo(route)
    assert.equal(meta.robots, 'index, follow')
    assert.equal(meta.canonicalPath, expectedPath)
    assert.ok(meta.title.length >= 20 && meta.title.length <= 70, `Unexpected title length: ${meta.title}`)
    assert.ok(
      meta.description.length >= 80 && meta.description.length <= 180,
      `Unexpected description length: ${meta.description}`,
    )
    assert.ok(!seenTitles.has(meta.title), `Duplicate title: ${meta.title}`)
    assert.ok(!seenDescriptions.has(meta.description), `Duplicate description: ${meta.description}`)
    seenTitles.add(meta.title)
    seenDescriptions.add(meta.description)
  }

  const privateRoutes = [
    { name: 'projects' },
    { name: 'project-new' },
    { name: 'onboarding', projectId: 'p1' },
    { name: 'workspace', projectId: 'p1' },
    { name: 'export', projectId: 'p1' },
    { name: 'admin' },
    { name: 'search' },
    { name: 'notifications' },
    { name: 'invite', token: 'secret_invite_token_value' },
    { name: 'unknown', path: '/missing' },
  ]
  for (const route of privateRoutes) {
    const meta = resolveRouteSeo(route)
    assert.equal(meta.robots, 'noindex, nofollow', `Expected noindex for ${route.name}`)
    if (route.name === 'invite' || route.name === 'unknown') {
      assert.equal(meta.canonicalPath, null)
    }
  }
  assert.equal(resolveRouteSeo({ name: 'workspace', projectId: 'p1' }, { projectError: 'not-found' }).canonicalPath, null)

  // Mock DOM check для applyDocumentSeo
  const makeNode = tagName => {
    const attrs = new Map()
    return {
      tagName,
      setAttribute(name, value) { attrs.set(name, String(value)) },
      getAttribute(name) { return attrs.get(name) ?? null },
      remove() {
        const idx = headChildren.indexOf(this)
        if (idx >= 0) headChildren.splice(idx, 1)
      },
    }
  }
  const headChildren = []
  const mockDoc = {
    title: '',
    head: {
      appendChild(node) { headChildren.push(node) },
      querySelector(selector) {
        const metaMatch = /^meta\[(name|property)="([^"]+)"\]$/.exec(selector)
        if (metaMatch) {
          return headChildren.find(n => n.tagName === 'meta' && n.getAttribute(metaMatch[1]) === metaMatch[2]) ?? null
        }
        if (selector === 'link[rel="canonical"]') {
          return headChildren.find(n => n.tagName === 'link' && n.getAttribute('rel') === 'canonical') ?? null
        }
        return null
      },
    },
    createElement(tag) { return makeNode(tag) },
  }

  applyDocumentSeo(resolveRouteSeo({ name: 'legal', document: 'terms' }), mockDoc, 'https://gupkamentor.example')
  assert.equal(mockDoc.head.querySelector('link[rel="canonical"]')?.getAttribute('href'), 'https://gupkamentor.example/terms')
  assert.equal(mockDoc.head.querySelector('meta[property="og:url"]')?.getAttribute('content'), 'https://gupkamentor.example/terms')
  assert.equal(mockDoc.head.querySelector('meta[property="og:image"]')?.getAttribute('content'), 'https://gupkamentor.example/og-cover.png')
  assert.equal(mockDoc.head.querySelector('meta[name="twitter:image"]')?.getAttribute('content'), 'https://gupkamentor.example/og-cover.png')
  assert.equal(mockDoc.head.querySelector('meta[name="robots"]')?.getAttribute('content'), 'index, follow')

  applyDocumentSeo(resolveRouteSeo({ name: 'invite', token: 'secret' }), mockDoc, 'https://gupkamentor.example')
  assert.equal(mockDoc.head.querySelector('link[rel="canonical"]'), null)
  assert.equal(mockDoc.head.querySelector('meta[property="og:url"]'), null)
  assert.equal(mockDoc.head.querySelector('meta[name="robots"]')?.getAttribute('content'), 'noindex, nofollow')
})

test('public/ статические SEO-файлы, иконки и og-cover.png валидны и закрывают приватные маршруты', () => {
  const publicDir = join(root, 'public')
  const robots = readFileSync(join(publicDir, 'robots.txt'), 'utf8')
  assert.match(robots, /User-agent: \*/)
  assert.match(robots, /User-agent: Yandex/)
  assert.match(robots, /Clean-param: from&utm_source/)
  assert.match(robots, /Sitemap: \/sitemap\.xml/)
  for (const blocked of ['/api/', '/projects/', '/projects', '/admin', '/search', '/notifications', '/invite']) {
    const matches = robots.match(new RegExp(`^Disallow: ${blocked.replace('/', '\\/')}$`, 'gm')) ?? []
    assert.equal(matches.length, 2, `Ожидался Disallow: ${blocked} в обеих секциях (* и Yandex)`)
  }
  assert.ok(!/Disallow:\s*\/assets\//.test(robots))

  const sitemap = readFileSync(join(publicDir, 'sitemap.xml'), 'utf8')
  assert.match(sitemap, /http:\/\/www\.sitemaps\.org\/schemas\/sitemap\/0\.9/)
  assert.ok(!/<lastmod>/i.test(sitemap), 'sitemap.xml не должен содержать фиктивные <lastmod>')
  const locs = [...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map(m => m[1])
  assert.deepEqual(locs, ['/', '/login', '/register', '/faq', '/terms', '/privacy', '/consent', '/cookies'])
  assert.deepEqual(findExternalHttpUrls(sitemap), [])

  const manifestRaw = readFileSync(join(publicDir, 'manifest.webmanifest'), 'utf8')
  const manifest = JSON.parse(manifestRaw)
  assert.equal(manifest.lang, 'ru')
  assert.equal(manifest.theme_color, '#f5f5f2')
  assert.equal(manifest.background_color, '#f5f5f2')
  assert.deepEqual(findExternalHttpUrls(manifestRaw), [])
  for (const icon of manifest.icons) {
    assert.ok(existsSync(join(publicDir, icon.src.replace(/^\//, ''))), `Не найдена иконка ${icon.src}`)
  }

  const faviconSvg = readFileSync(join(publicDir, 'favicon.svg'), 'utf8')
  assert.match(faviconSvg, /#1d1d1a/i)
  assert.match(faviconSvg, /#1a6fd1/i)
  assert.deepEqual(findExternalHttpUrls(faviconSvg), [])

  const pngExpectations = [
    ['og-cover.png', 1200, 630],
    ['apple-touch-icon.png', 180, 180],
    ['icon-192.png', 192, 192],
    ['icon-512.png', 512, 512],
  ]
  for (const [fileName, width, height] of pngExpectations) {
    const buf = readFileSync(join(publicDir, fileName))
    assert.equal(buf.subarray(0, 8).toString('hex'), '89504e470d0a1a0a', `${fileName} не PNG`)
    assert.equal(buf.readUInt32BE(16), width, `${fileName} width`)
    assert.equal(buf.readUInt32BE(20), height, `${fileName} height`)
  }

  const icoBuf = readFileSync(join(publicDir, 'favicon.ico'))
  assert.equal(icoBuf.readUInt16LE(0), 0)
  assert.equal(icoBuf.readUInt16LE(2), 1)
  assert.equal(icoBuf.readUInt16LE(4), 1)
  assert.equal(icoBuf.readUInt8(6), 32)
  assert.equal(icoBuf.readUInt8(7), 32)

  for (const errFile of ['404.html', '500.html', '503.html']) {
    const html = readFileSync(join(publicDir, errFile), 'utf8')
    assert.match(html, /<meta name="robots" content="noindex, nofollow">/, errFile)
    assert.match(html, /<link rel="icon" type="image\/svg\+xml" href="\/favicon\.svg">/, errFile)
  }
})

test('нативный deploy/Caddyfile, frontend_serving.py и security_headers.py соблюдают SEO/CSP/no-store контракты, а vite.config.ts резолвит origin', async () => {
  const caddyfile = readFileSync(resolve(root, '..', 'deploy', 'Caddyfile'), 'utf8')
  assert.ok(caddyfile.includes('127.0.0.1:8000'), 'deploy/Caddyfile обязан проксировать на 127.0.0.1:8000')
  assert.ok(!caddyfile.includes('backend:8000'), 'deploy/Caddyfile не должен содержать Docker-хост backend:8000')
  assert.ok(!caddyfile.includes('flush_interval -1'), 'глобальный flush_interval -1 ломает отмену запросов при disconnect клиента')
  assert.match(caddyfile, /\(security_headers\)/)
  assert.match(caddyfile, /-Server/)
  assert.match(caddyfile, /handle_errors 413/)
  assert.match(caddyfile, /handle_errors \{/)
  assert.match(caddyfile, /Cache-Control "no-store"/)
  assert.match(caddyfile, /X-Robots-Tag "noindex, nofollow"/)
  assert.match(caddyfile, /encode zstd gzip/)
  assert.match(caddyfile, /max_size 2MB/)
  assert.match(caddyfile, /read_timeout 120s/)
  assert.match(caddyfile, /write_timeout 90s/)

  const frontendServing = readFileSync(resolve(root, '..', 'backend', 'app', 'core', 'frontend_serving.py'), 'utf8')
  for (const seoPath of [
    '/robots.txt',
    '/sitemap.xml',
    '/manifest.webmanifest',
    '/favicon.svg',
    '/favicon.ico',
    '/apple-touch-icon.png',
    '/icon-192.png',
    '/icon-512.png',
    '/og-cover.png',
  ]) {
    assert.ok(frontendServing.includes(`"${seoPath}":`), `Отсутствует маршрут ${seoPath} в frontend_serving.py`)
  }
  assert.match(frontendServing, /"Cross-Origin-Resource-Policy": "cross-origin"/)
  assert.match(frontendServing, /PUBLIC_SPA_RE\s*=\s*re\.compile\(/)
  assert.match(frontendServing, /PRIVATE_SPA_RE\s*=\s*re\.compile\(/)
  const publicBranch = frontendServing.match(/if PUBLIC_SPA_RE\.fullmatch\(norm_path\):[\s\S]*?(?=if PRIVATE_SPA_RE)/)?.[0] ?? ''
  const privateBranch = frontendServing.match(/if PRIVATE_SPA_RE\.fullmatch\(norm_path\):[\s\S]*?(?=if not_found_html)/)?.[0] ?? ''
  assert.ok(publicBranch && !publicBranch.includes('_NO_INDEX_HEADERS'), 'PUBLIC_SPA_RE не должен отдавать X-Robots-Tag noindex')
  assert.ok(privateBranch && privateBranch.includes('_NO_INDEX_HEADERS'), 'PRIVATE_SPA_RE обязан отдавать X-Robots-Tag noindex, nofollow')

  const securityHeaders = readFileSync(resolve(root, '..', 'backend', 'app', 'core', 'security_headers.py'), 'utf8')
  assert.match(securityHeaders, /"default-src 'self'/)
  assert.match(securityHeaders, /"X-Frame-Options": "DENY"/)
  assert.match(securityHeaders, /"Cache-Control"\] = \(/)
  assert.match(securityHeaders, /"no-cache, no-store, no-transform"/)
  assert.match(securityHeaders, /else "no-store"/)
  assert.match(securityHeaders, /"X-Robots-Tag"\] = "noindex, nofollow"/)
  assert.match(securityHeaders, /def is_api_path\(path: str\) -> bool:/)

  const { resolveSiteUrl, rewriteRobotsTxt, rewriteSeoHtml, rewriteSitemapXml, renderRouteSeoHtml } =
    await vite.ssrLoadModule('/vite.config.ts')

  assert.equal(resolveSiteUrl({}), '')
  assert.equal(resolveSiteUrl({ GUPKAMENTOR_DOMAIN: ':80' }), '')
  assert.equal(resolveSiteUrl({ GUPKAMENTOR_DOMAIN: 'localhost:5173' }), '')
  assert.equal(resolveSiteUrl({ VITE_SITE_URL: 'https://127.0.0.1:8080' }), '')
  assert.equal(resolveSiteUrl({ VITE_SITE_URL: 'bad<script>' }), '')
  assert.equal(resolveSiteUrl({ GUPKAMENTOR_DOMAIN: 'gupkamentor.example' }), 'https://gupkamentor.example')
  assert.equal(resolveSiteUrl({ VITE_SITE_URL: 'https://gupkamentor.example/' }), 'https://gupkamentor.example')

  const rawIndexHtml = readFileSync(join(root, 'index.html'), 'utf8')
  const rewrittenHtml = rewriteSeoHtml(rawIndexHtml, 'https://gupkamentor.example')
  assert.match(rewrittenHtml, /<link rel="canonical" href="https:\/\/gupkamentor\.example\/" \/>/)
  assert.match(rewrittenHtml, /<meta property="og:url" content="https:\/\/gupkamentor\.example\/" \/>/)
  assert.match(rewrittenHtml, /<meta property="og:image" content="https:\/\/gupkamentor\.example\/og-cover\.png" \/>/)
  assert.match(rewrittenHtml, /<meta name="twitter:image" content="https:\/\/gupkamentor\.example\/og-cover\.png" \/>/)
  const unchangedHtml = rewriteSeoHtml(rawIndexHtml, '')
  assert.match(unchangedHtml, /<link rel="canonical" href="\/" \/>/)
  assert.match(unchangedHtml, /<meta property="og:url" content="\/" \/>/)

  // renderRouteSeoHtml: XSS escaping + unique meta per public route
  const xssHtml = renderRouteSeoHtml(
    rawIndexHtml,
    {
      path: '/faq" onclick="alert(1)',
      title: 'T & <script>alert(1)</script> "$&"',
      description: "D <img src=x onerror='alert(2)'> & $$",
    },
    'https://gupkamentor.example',
  )
  assert.ok(!xssHtml.includes('<script>alert(1)</script>'))
  assert.ok(!xssHtml.includes('<img src=x'))
  assert.ok(xssHtml.includes('<title>T &amp; &lt;script&gt;alert(1)&lt;/script&gt; &quot;$&amp;&quot;</title>'))
  assert.ok(xssHtml.includes('content="D &lt;img src=x onerror=&#39;alert(2)&#39;&gt; &amp; $$"'))
  assert.ok(
    xssHtml.includes('<link rel="canonical" href="https://gupkamentor.example/faq&quot; onclick=&quot;alert(1)" />'),
  )

  const { PUBLIC_ROUTE_SEO_MANIFEST } = await vite.ssrLoadModule('/src/seo.ts')
  assert.equal(PUBLIC_ROUTE_SEO_MANIFEST.length, 8)
  const renderedTitles = new Set()
  const renderedDescs = new Set()
  for (const entry of PUBLIC_ROUTE_SEO_MANIFEST) {
    const out = renderRouteSeoHtml(rawIndexHtml, entry, 'https://gupkamentor.example')
    const expectedUrl = `https://gupkamentor.example${entry.path}`
    assert.ok(out.includes(`<title>${entry.title}</title>`), `title mismatch for ${entry.path}`)
    assert.ok(out.includes(`<meta name="description" content="${entry.description}" />`), `desc mismatch for ${entry.path}`)
    assert.ok(out.includes(`<link rel="canonical" href="${expectedUrl}" />`), `canonical mismatch for ${entry.path}`)
    assert.ok(out.includes(`<meta property="og:url" content="${expectedUrl}" />`), `og:url mismatch for ${entry.path}`)
    assert.ok(out.includes(`<meta property="og:title" content="${entry.title}" />`), `og:title mismatch for ${entry.path}`)
    assert.ok(
      out.includes(`<meta property="og:description" content="${entry.description}" />`),
      `og:description mismatch for ${entry.path}`,
    )
    assert.ok(out.includes(`<meta name="twitter:title" content="${entry.title}" />`), `twitter:title mismatch for ${entry.path}`)
    assert.ok(
      out.includes(`<meta name="twitter:description" content="${entry.description}" />`),
      `twitter:description mismatch for ${entry.path}`,
    )
    assert.ok(!renderedTitles.has(entry.title), `Duplicate rendered title: ${entry.title}`)
    assert.ok(!renderedDescs.has(entry.description), `Duplicate rendered description: ${entry.description}`)
    renderedTitles.add(entry.title)
    renderedDescs.add(entry.description)

    const relOut = renderRouteSeoHtml(rawIndexHtml, entry, '')
    assert.ok(relOut.includes(`<link rel="canonical" href="${entry.path}" />`), `relative canonical mismatch for ${entry.path}`)
    assert.ok(relOut.includes(`<meta property="og:url" content="${entry.path}" />`), `relative og:url mismatch for ${entry.path}`)
  }
  const rewrittenLdMatch = rewrittenHtml.match(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/)
  assert.ok(rewrittenLdMatch)
  assert.equal(JSON.parse(rewrittenLdMatch[1]).url, 'https://gupkamentor.example/')
  assert.equal(
    rewriteRobotsTxt('Sitemap: /sitemap.xml\n', 'https://gupkamentor.example'),
    'Sitemap: https://gupkamentor.example/sitemap.xml\n',
  )
  assert.equal(
    rewriteSitemapXml('<url><loc>/faq</loc></url>', 'https://gupkamentor.example'),
    '<url><loc>https://gupkamentor.example/faq</loc></url>',
  )
})

test('LegalLinks группирует 4 правовых документа и FAQ в два сбалансированных ряда', async () => {
  const { LegalLinks } = await vite.ssrLoadModule('/src/Legal.tsx')
  const html = renderToStaticMarkup(createElement(LegalLinks, { active: 'faq' }))
  assert.match(html, /<nav class="legal-links" aria-label="Правовые документы">/)
  const rows = [...html.matchAll(/<div class="legal-links-row">([\s\S]*?)<\/div>/g)].map(m => m[1])
  assert.equal(rows.length, 2)
  assert.equal((rows[0].match(/<a /g) ?? []).length, 2)
  assert.equal((rows[1].match(/<a /g) ?? []).length, 3)
  assert.match(rows[1], /aria-current="page"[^>]*>FAQ</)
})

test('Registration показывает подсказку по допустимой почте и связывает её с полем email', async () => {
  const { Registration, formatRegistrationEmailHint, formatRegistrationEmailPlaceholder } =
    await vite.ssrLoadModule('/src/Registration.tsx')
  const defaultHint = formatRegistrationEmailHint({})
  assert.match(defaultHint, /рабочая или личная почта/i)
  const restrictedHint = formatRegistrationEmailHint({ VITE_ALLOWED_EMAIL_DOMAINS: 'example.com, @corp.example' })
  assert.match(restrictedHint, /@example\.com, @corp\.example/)
  assert.equal(formatRegistrationEmailPlaceholder({}), 'name@example.com')
  assert.equal(formatRegistrationEmailPlaceholder({ VITE_ALLOWED_EMAIL_DOMAINS: '@example.com, corp.example' }), 'name@example.com')

  const regHtml = renderToStaticMarkup(createElement(Registration, { profile: null, onComplete: () => {} }))
  assert.match(regHtml, /<input[^>]*aria-describedby="registration-email-hint"[^>]*id="email"/)
  assert.match(regHtml, /<p class="field-hint" id="registration-email-hint">/)
})

test('PasswordReset связывает поле email с подсказкой без сырого /faq и styles.css задаёт 44px цели и focus-visible на узком экране', async () => {
  const { PasswordReset } = await vite.ssrLoadModule('/src/PasswordReset.tsx')
  const html = renderToStaticMarkup(createElement(PasswordReset, { initialEmail: '', onBack: () => {} }))
  assert.match(html, /href="\/faq#faq-access"[^>]*>Не пришёл код\?/)
  assert.ok(!html.includes('Помощь с доступом'))
  assert.ok(!html.includes('справка по сервису — /faq'))
  assert.ok(!/>[^<]*\/faq[^<]*</.test(html), 'Не должно быть сырого текста /faq в разметке восстановления')
  assert.match(html, /<input[^>]*id="reset-email"[^>]*aria-describedby="reset-email-hint"|<input[^>]*aria-describedby="reset-email-hint"[^>]*id="reset-email"/)
  assert.match(
    html,
    /<p class="field-hint" id="reset-email-hint">Код отправляется только на подтверждённый адрес почты и действует 10 минут\.<\/p>/,
  )

  const stylesCss = readFileSync(join(root, 'src', 'styles.css'), 'utf8')
  const baseTextButtonIdx = stylesCss.indexOf('.registration-form > .text-button,\n.registration-login .text-button {')
  const baseLegalLinkIdx = stylesCss.indexOf('.legal-links a {')
  assert.ok(baseTextButtonIdx >= 0 && baseLegalLinkIdx >= 0)

  const mobileMatches = [...stylesCss.matchAll(/@media \(max-width: 767px\) \{[\s\S]*?\n\}/g)]
  const lastMobile = mobileMatches.at(-1)
  assert.ok(lastMobile && lastMobile.index > baseLegalLinkIdx, 'Финальный @media (max-width: 767px) должен идти после базовых правил')
  assert.match(lastMobile[0], /\.registration-form > \.text-button,\s*\.registration-login \.text-button\s*\{\s*min-height:\s*44px;\s*\}/)
  assert.match(lastMobile[0], /\.legal-links a\s*\{\s*min-height:\s*44px;\s*min-width:\s*44px;\s*\}/)

  const coarseMatches = [...stylesCss.matchAll(/@media \(pointer: coarse\) \{[\s\S]*?\n\}/g)]
  const lastCoarse = coarseMatches.at(-1)
  assert.ok(lastCoarse && lastCoarse.index > baseLegalLinkIdx, 'Финальный @media (pointer: coarse) должен идти после базовых правил')
  assert.match(lastCoarse[0], /\.registration-form > \.text-button,[\s\S]*\.registration-login \.text-button,[\s\S]*\.legal-links a\s*\{\s*min-height:\s*44px;\s*\}/)
  assert.match(lastCoarse[0], /\.legal-links a\s*\{\s*min-width:\s*44px;\s*\}/)

  const smallMedia = stylesCss.match(/@media \(max-width: 519px\) \{[\s\S]*?\n\}/)?.[0] ?? ''
  assert.match(smallMedia, /\.legal-links-row,\s*\.registration-content \.legal-links-row[\s\S]*flex-wrap:\s*wrap;/)

  assert.match(
    stylesCss,
    /\.registration-form > \.text-button:focus-visible,\s*\.registration-login \.text-button:focus-visible,\s*\.legal-links a:focus-visible\s*\{\s*outline:\s*2px solid var\(--accent\);\s*outline-offset:\s*2px;\s*\}/,
  )
})

test('LegalPage добавляет оглавление с рабочими якорями для длинных документов и единый блок возврата', async () => {
  const { LegalPage, legalDocuments } = await vite.ssrLoadModule('/src/Legal.tsx')

  for (const doc of ['terms', 'privacy', 'consent']) {
    const anonHtml = renderToStaticMarkup(createElement(LegalPage, { document: doc }))
    assert.match(anonHtml, /<article id="document-top"/)
    assert.match(anonHtml, /<nav class="legal-toc" aria-label="Содержание документа">/)
    const tocTargets = [...anonHtml.matchAll(/class="legal-toc-list"[\s\S]*?<\/nav>/g)][0][0]
      .match(/href="#([^"]+)"/g)
      ?.map(item => item.slice(7, -1)) ?? []
    assert.equal(tocTargets.length, legalDocuments[doc].sections.length)
    for (const targetId of tocTargets) {
      assert.ok(anonHtml.includes(`id="${targetId}"`), `${doc}: отсутствует секция id=${targetId}`)
    }
    for (const paragraph of legalDocuments[doc].paragraphs) {
      assert.ok(anonHtml.includes(paragraph), `${doc}: изменился текст абзаца`)
    }
    assert.match(anonHtml, /href="\/login"[^>]*>Вернуться к входу/)
    assert.match(anonHtml, /href="\/register"[^>]*>К регистрации/)
    assert.match(anonHtml, /href="#document-top"[^>]*>Наверх/)

    const authHtml = renderToStaticMarkup(
      createElement(LegalPage, {
        document: doc,
        profile: {
          id: 'u1',
          name: 'Алиса',
          email: 'a@urfu.ru',
          created_at: '2026-12-14T00:00:00Z',
        },
      }),
    )
    assert.match(authHtml, /class="legal-return"[\s\S]*href="\/projects"[^>]*>К проектам/)
    assert.ok(!authHtml.includes('Вернуться к входу'))
  }

  const cookiesHtml = renderToStaticMarkup(createElement(LegalPage, { document: 'cookies' }))
  assert.ok(!cookiesHtml.includes('class="legal-toc"'))
  assert.ok(!cookiesHtml.includes('href="#document-top"'))
})

test('Help выносит ключевые практические сценарии наверх, включает faq-handoff, клавиатурную навигацию и блок возврата', async () => {
  const { Help, nextFaqSummaryIndex } = await vite.ssrLoadModule('/src/Help.tsx')
  assert.equal(nextFaqSummaryIndex(0, 6, 'ArrowDown'), 1)
  assert.equal(nextFaqSummaryIndex(5, 6, 'ArrowDown'), 0)
  assert.equal(nextFaqSummaryIndex(0, 6, 'ArrowUp'), 5)
  assert.equal(nextFaqSummaryIndex(3, 6, 'Home'), 0)
  assert.equal(nextFaqSummaryIndex(1, 6, 'End'), 5)
  assert.equal(nextFaqSummaryIndex(0, 6, 'Enter'), null)

  const html = renderToStaticMarkup(createElement(Help))
  const ids = [...html.matchAll(/<details[^>]*id="(faq-[^"]+)"/g)].map(m => m[1])
  assert.deepEqual(ids, ['faq-team', 'faq-materials', 'faq-drafts', 'faq-access', 'faq-quotes', 'faq-handoff'])
  assert.match(html, /Зачем в экспорте карточки решения упражнение «Передай решение»\?/)
  assert.match(html, /Упражнение «Передай решение» помогает проверить, понимает ли команда смысл правки без автора/)
  assert.match(html, /class="legal-return"[\s\S]*href="\/login"[^>]*>Вернуться к входу/)
  assert.match(html, /href="\/register"[^>]*>К регистрации/)
})

test('Onboarding на шаге 2 выделяет номер шага и поясняет приглашение через Команду проекта', async () => {
  const { Onboarding } = await vite.ssrLoadModule('/src/Onboarding.tsx')
  const html = renderToStaticMarkup(
    createElement(Onboarding, {
      profile: {
        id: 'u1',
        name: 'Денис',
        email: 'denis@urfu.ru',
        created_at: '2026-12-14T00:00:00Z',
      },
      project: {
        id: 'p1',
        title: 'Учебный проект',
        description: '',
        onboarding_completed: false,
        onboarding: { idea_summary: 'Идея', needs_idea_help: false, team_info: '', experience_level: '' },
        backlog_version: 1,
        created_at: '2026-12-14T00:00:00Z',
        updated_at: '2026-12-14T00:00:00Z',
      },
      initialStep: 1,
      onBack: () => {},
      onComplete: () => {},
    }),
  )

  assert.match(html, /class="onboarding-step-pill"[^>]*>Шаг 2 из 3<\/p>/)
  assert.match(html, /<li[^>]*class="onboarding-step-reached"[^>]*>1\. Идея<\/li>/)
  assert.match(html, /<li[^>]*aria-current="step"[^>]*class="onboarding-step-reached"[^>]*>2\. Команда<\/li>/)
  assert.match(html, /<li>3\. Опыт<\/li>/)
  assert.match(html, /aria-describedby="onboarding-description onboarding-team-note"/)
  assert.match(
    html,
    /<p class="onboarding-team-note" id="onboarding-team-note" role="note">[^<]*«Команда проекта» → «Участники»/,
  )
})

test('AdminPanelView показывает предпросмотр адресатов объявления, предупреждение и раздельные кнопки модерации', async () => {
  const { AdminPanelView } = await vite.ssrLoadModule('/src/Admin.tsx')
  const accounts = [
    {
      id: 'u1',
      name: 'Алиса',
      email: 'alice@urfu.ru',
      is_admin: false,
      banned_until: null,
      ban_reason: null,
      turns: 2,
      model_requests: 2,
      prompt_tokens: 10,
      completion_tokens: 20,
      measured_turns: 2,
    },
    {
      id: 'u2',
      name: 'Борис',
      email: 'boris@urfu.ru',
      is_admin: false,
      banned_until: '2099-01-01T00:00:00Z',
      ban_reason: 'Нарушение правил',
      turns: 1,
      model_requests: 1,
      prompt_tokens: 5,
      completion_tokens: 10,
      measured_turns: 1,
    },
  ]

  const html = renderToStaticMarkup(
    createElement(AdminPanelView, { accounts, activeTab: 'actions' }),
  )
  assert.match(
    html,
    /class="admin-caution-banner"[\s\S]*class="admin-announcement-preview" role="note"[\s\S]*Адресаты объявления: все активные пользователи сервиса[\s\S]*Загружено аккаунтов на странице: 2, активных без блокировки: 1\.[\s\S]*id="announcement-heading"/,
  )
  assert.match(html, /<button type="button" class="support-secondary-btn"[^>]*>Заблокировать<\/button>/)
  assert.match(html, /<button type="button" class="support-secondary-btn"[^>]*>Разблокировать<\/button>/)
  assert.match(html, /<button type="button" class="text-button admin-action-danger"[^>]*>Удалить<\/button>/)

  const loadingHtml = renderToStaticMarkup(
    createElement(AdminPanelView, { accounts: null, activeTab: 'actions' }),
  )
  assert.match(loadingHtml, /class="admin-announcement-preview"/)
  assert.match(loadingHtml, /Список аккаунтов загружается/)
})

test('seo.ts и Help.tsx формируют безопасный JSON-LD FAQPage строго по 6 видимым вопросам и очищают тег при уходе', async () => {
  const [{ FAQ_JSONLD_SCRIPT_ID, buildFaqPageJsonLd, serializeJsonLd, syncFaqJsonLd }, { buildFaqItems }, { resolvePilotOperator }] =
    await Promise.all([
      vite.ssrLoadModule('/src/seo.ts'),
      vite.ssrLoadModule('/src/Help.tsx'),
      vite.ssrLoadModule('/src/Legal.tsx'),
    ])

  const faqItems = buildFaqItems(resolvePilotOperator({}))
  assert.equal(faqItems.length, 6)

  const jsonLd = buildFaqPageJsonLd(faqItems)
  assert.equal(jsonLd['@context'], 'https://schema.org')
  assert.equal(jsonLd['@type'], 'FAQPage')
  assert.equal(jsonLd.mainEntity.length, 6)
  assert.deepEqual(
    jsonLd.mainEntity.map(entry => ({
      type: entry['@type'],
      question: entry.name,
      answerType: entry.acceptedAnswer['@type'],
      answer: entry.acceptedAnswer.text,
    })),
    faqItems.map(item => ({
      type: 'Question',
      question: item.question,
      answerType: 'Answer',
      answer: item.answer,
    })),
  )

  const unsafePayload = { text: '</script><script>alert(1)</script>\u2028\u2029' }
  const serialized = serializeJsonLd(unsafePayload)
  assert.ok(!serialized.includes('<'))
  assert.ok(serialized.includes('\\u003c'))
  assert.ok(serialized.includes('\\u2028'))
  assert.ok(serialized.includes('\\u2029'))
  assert.deepEqual(JSON.parse(serialized), unsafePayload)

  const headChildren = []
  const makeNode = tagName => {
    const attrs = new Map()
    return {
      tagName,
      textContent: '',
      setAttribute(name, value) { attrs.set(name, String(value)) },
      getAttribute(name) { return attrs.get(name) ?? null },
      remove() {
        const idx = headChildren.indexOf(this)
        if (idx >= 0) headChildren.splice(idx, 1)
      },
    }
  }
  const mockDoc = {
    head: {
      appendChild(node) { headChildren.push(node) },
      querySelector(selector) {
        const scriptMatch = /^script#([A-Za-z0-9_-]+)$/.exec(selector)
        if (scriptMatch) {
          return headChildren.find(n => n.tagName === 'script' && n.getAttribute('id') === scriptMatch[1]) ?? null
        }
        return null
      },
    },
    createElement(tag) { return makeNode(tag) },
  }

  const cleanupFirst = syncFaqJsonLd(faqItems, mockDoc)
  assert.equal(headChildren.length, 1)
  const scriptNode = mockDoc.head.querySelector(`script#${FAQ_JSONLD_SCRIPT_ID}`)
  assert.ok(scriptNode)
  assert.equal(scriptNode.getAttribute('type'), 'application/ld+json')
  assert.equal(scriptNode.getAttribute('id'), FAQ_JSONLD_SCRIPT_ID)
  const parsed = JSON.parse(scriptNode.textContent)
  assert.equal(parsed['@type'], 'FAQPage')
  assert.equal(parsed.mainEntity.length, 6)
  assert.deepEqual(parsed.mainEntity.map(q => q.name), faqItems.map(i => i.question))

  const cleanupSecond = syncFaqJsonLd(faqItems, mockDoc)
  assert.equal(headChildren.length, 1, 'Повторный вызов syncFaqJsonLd не должен создавать дублей')
  cleanupSecond()
  assert.equal(headChildren.length, 0)
  assert.equal(mockDoc.head.querySelector(`script#${FAQ_JSONLD_SCRIPT_ID}`), null)

  cleanupFirst()
  syncFaqJsonLd(faqItems, mockDoc)
  assert.equal(headChildren.length, 1)
  syncFaqJsonLd(null, mockDoc)
  assert.equal(headChildren.length, 0)
})

test('LandingPage рендерится в SSR для гостя и авторизованного пользователя без внешних URL, чужих брендов и абсолютных гарантий ПДн', async () => {
  const { LandingPage } = await vite.ssrLoadModule('/src/landing/LandingPage.tsx')
  const { rewriteSeoHtml } = await vite.ssrLoadModule('/vite.config.ts')

  const guestHtml = renderToStaticMarkup(createElement(LandingPage, { isAuthenticated: false }))
  assert.ok(guestHtml.includes('GupkaMentor'))
  assert.ok(guestHtml.includes('Начать проект'))
  assert.ok(guestHtml.includes('Войти'))
  assert.ok(guestHtml.includes('href="/register"'))
  assert.ok(!/0 ПДн|0 PII|0 утечек|вырезает персональные данные/i.test(guestHtml))
  assert.deepEqual(findExternalHttpUrls(guestHtml), [])
  assert.ok(!/cofounder/i.test(guestHtml), 'В лендинге не должно быть упоминаний Cofounder')

  const authHtml = renderToStaticMarkup(
    createElement(LandingPage, { isAuthenticated: true, userName: 'Алиса' }),
  )
  assert.ok(authHtml.includes('Мои проекты'))
  assert.ok(!authHtml.includes('href="/register"'), 'Авторизованного пользователя нельзя вести на /register')
  assert.ok(!authHtml.includes('Создать такой же проект'))
  assert.ok(!/0 ПДн|0 PII|0 утечек|вырезает персональные данные/i.test(authHtml))
  assert.deepEqual(findExternalHttpUrls(authHtml), [])
  assert.ok(!/cofounder/i.test(authHtml), 'В лендинге не должно быть упоминаний Cofounder')

  const rawIndex = readFileSync(join(root, 'index.html'), 'utf8')
  const once = rewriteSeoHtml(rawIndex, 'https://gupkamentor.example')
  const twice = rewriteSeoHtml(once, 'https://gupkamentor.example')
  assert.equal((twice.match(/"url":/g) ?? []).length, 1, 'rewriteSeoHtml не должен дублировать JSON-LD url')

  const { legalDocuments } = await vite.ssrLoadModule('/src/Legal.tsx')
  assert.match(legalDocuments.cookies.paragraphs.join(' '), /gm_theme/)
})

test('На лендинге семь локальных сцен WebP, девять терминов попадают в рамки сетки 18×7', async () => {
  const { LandingPage } = await vite.ssrLoadModule('/src/landing/LandingPage.tsx')
  const { DISCOVERY_GRID_LINES, DISCOVERY_CAPSULES } = await vite.ssrLoadModule('/src/landing/landingData.ts')
  const html = renderToStaticMarkup(createElement(LandingPage))
  const scenes = [...html.matchAll(/<img [^>]*src="(\/src\/landing\/assets\/[a-z-]+\.webp)"/g)]
  assert.equal(new Set(scenes.map(match => match[1])).size, 7)
  for (const [, path] of scenes) {
    const file = readFileSync(join(root, path))
    assert.equal(file.toString('ascii', 8, 12), 'WEBP')
  }
  assert.equal(DISCOVERY_GRID_LINES.length, 7)
  for (const row of DISCOVERY_GRID_LINES) assert.equal(row.length, 18)
  assert.equal(DISCOVERY_CAPSULES.length, 9)
  for (const { row, startCol, length, word } of DISCOVERY_CAPSULES) {
    assert.equal(DISCOVERY_GRID_LINES[row].slice(startCol, startCol + length), word)
  }
})

test('Лендинг предлагает отдельную мобильную сцену и управляемые примеры без автоприменения', async () => {
  const { LandingPage } = await vite.ssrLoadModule('/src/landing/LandingPage.tsx')
  const html = renderToStaticMarkup(createElement(LandingPage))
  assert.match(html, /<picture[^>]*>[\s\S]*?<source [^>]*hero-mobile\.webp/)
  assert.equal(readFileSync(join(root, 'src/landing/assets/hero-mobile.webp')).toString('ascii', 8, 12), 'WEBP')
  assert.match(html, /Пропустить показ/)
  assert.match(html, /Применить черновик/)
  assert.equal((html.match(/class="gm-bento-card"/g) ?? []).length, 6)
  assert.match(html, /type="range" min="28" max="56"/)
  assert.match(html, /Применить в примере/)
  assert.equal((html.match(/class="gm-discovery-terms"/g) ?? []).length, 1)
})

test('Бэклог и спринт в демо содержат одни и те же пять задач без учёта резерва', async () => {
  const { BACKLOG_ITEMS, plannedHours } = await vite.ssrLoadModule('/src/landing/sampleSprint.ts')
  const { InteractiveWorkspaceDemo } = await vite.ssrLoadModule('/src/landing/InteractiveWorkspaceDemo.tsx')
  assert.equal(BACKLOG_ITEMS.length, 5)
  assert.equal(plannedHours, 36)
  for (const activeStageId of ['backlog', 'sprint']) {
    const html = renderToStaticMarkup(createElement(InteractiveWorkspaceDemo, { activeStageId }))
    const rows = [...html.matchAll(/<li class="gm-demo-list-row">(.*?)<\/li>/g)]
    assert.equal(rows.length, BACKLOG_ITEMS.length)
    BACKLOG_ITEMS.forEach(({ title, hours }, index) => {
      assert.ok(rows[index][1].includes(title))
      assert.ok(rows[index][1].includes('>' + hours + ' ч<'))
    })
    if (activeStageId === 'sprint') assert.match(html, /Резерв на проверку · 4 ч/)
  }
})
