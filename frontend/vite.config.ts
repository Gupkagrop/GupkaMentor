import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { defineConfig, type Plugin } from 'vite'
import { PUBLIC_ROUTE_SEO_MANIFEST } from './src/seo.ts'

/** Извлекает безопасный https-origin из VITE_SITE_URL или GUPKAMENTOR_DOMAIN (иначе пустая строка). */
export function resolveSiteUrl(
  env: { VITE_SITE_URL?: string; GUPKAMENTOR_DOMAIN?: string } = process.env,
): string {
  const raw = (env.VITE_SITE_URL ?? '').trim() || (env.GUPKAMENTOR_DOMAIN ?? '').trim()
  if (!raw || raw.startsWith(':') || /[<>"'&\s]/.test(raw)) return ''

  const withScheme = /^https?:\/\//i.test(raw) ? raw : `https://${raw}`
  let parsed: URL
  try {
    parsed = new URL(withScheme)
  } catch {
    return ''
  }

  const host = parsed.hostname.toLowerCase()
  if (!host || host === 'localhost' || host === '127.0.0.1' || host === '0.0.0.0') return ''
  if (parsed.username || parsed.password) return ''

  return `https://${parsed.host}`
}

function escapeHtml(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;')
}

export function rewriteSeoHtml(html: string, siteUrl: string): string {
  if (!siteUrl) return html
  let next = html
    .replace('rel="canonical" href="/"', `rel="canonical" href="${siteUrl}/"`)
    .replace('property="og:url" content="/"', `property="og:url" content="${siteUrl}/"`)
    .replaceAll('content="/og-cover.png"', `content="${siteUrl}/og-cover.png"`)
  if (!/"@type":\s*"WebApplication",[\s\S]*?"url":/.test(next)) {
    next = next.replace(
      '"@type": "WebApplication",',
      `"@type": "WebApplication",\n        "url": "${siteUrl}/",`,
    )
  }
  return next
}

/** Генерирует безопасную HTML-оболочку публичного маршрута с уникальными метатегами и canonical. */
export function renderRouteSeoHtml(
  baseHtml: string,
  meta: { path: string; title: string; description: string },
  siteUrl: string,
): string {
  const safeTitle = escapeHtml(meta.title)
  const safeDescription = escapeHtml(meta.description)
  const safeUrl = escapeHtml(siteUrl ? `${siteUrl}${meta.path}` : meta.path)

  return baseHtml
    .replace(/<title>[\s\S]*?<\/title>/, () => `<title>${safeTitle}</title>`)
    .replace(
      /<meta\s+name="description"\s+content="[^"]*"\s*\/?>/,
      () => `<meta name="description" content="${safeDescription}" />`,
    )
    .replace(
      /<link\s+rel="canonical"\s+href="[^"]*"\s*\/?>/,
      () => `<link rel="canonical" href="${safeUrl}" />`,
    )
    .replace(
      /<meta\s+property="og:url"\s+content="[^"]*"\s*\/?>/,
      () => `<meta property="og:url" content="${safeUrl}" />`,
    )
    .replace(
      /<meta\s+property="og:title"\s+content="[^"]*"\s*\/?>/,
      () => `<meta property="og:title" content="${safeTitle}" />`,
    )
    .replace(
      /<meta\s+property="og:description"\s+content="[^"]*"\s*\/?>/,
      () => `<meta property="og:description" content="${safeDescription}" />`,
    )
    .replace(
      /<meta\s+name="twitter:title"\s+content="[^"]*"\s*\/?>/,
      () => `<meta name="twitter:title" content="${safeTitle}" />`,
    )
    .replace(
      /<meta\s+name="twitter:description"\s+content="[^"]*"\s*\/?>/,
      () => `<meta name="twitter:description" content="${safeDescription}" />`,
    )
}

export function rewriteRobotsTxt(content: string, siteUrl: string): string {
  if (!siteUrl) return content
  return content.replace(/^Sitemap:\s*\/sitemap\.xml$/m, `Sitemap: ${siteUrl}/sitemap.xml`)
}

export function rewriteSitemapXml(content: string, siteUrl: string): string {
  if (!siteUrl) return content
  return content.replaceAll('<loc>/', `<loc>${siteUrl}/`)
}

function seoOriginPlugin(siteUrl: string): Plugin {
  let outDir = ''
  let landingChunk: string | undefined
  let landingStyles: string[] = []
  let mobileHero: string | undefined
  let compactHero: string | undefined
  let heroCyrillicFont: string | undefined
  const canonicalToken = 'https://gupkamentor-canonical.invalid/'
  return {
    name: 'gupkamentor-seo-origin',
    apply: 'build',
    configResolved(config) {
      outDir = resolve(config.root, config.build.outDir)
    },
    generateBundle(_, bundle) {
      const landing = Object.values(bundle).find(item =>
        item.type === 'chunk' && item.name === 'LandingPage',
      )
      if (landing?.type !== 'chunk') this.error('Не найден модуль лендинга для предварительной загрузки')
      landingChunk = landing.fileName
      landingStyles = [...(landing.viteMetadata?.importedCss ?? [])]
      const assets = Object.keys(bundle)
      mobileHero = assets.find(name => /\/hero-mobile-(?!640-)[\w-]+\.webp$/.test(name))
      compactHero = assets.find(name => /\/hero-mobile-640-[\w-]+\.webp$/.test(name))
      heroCyrillicFont = assets.find(name => /\/inter-cyrillic-400-normal-[\w-]+\.woff2$/.test(name))
    },
    transformIndexHtml: {
      order: 'pre',
      handler(html) {
        // Vite 7 attempts to read `public/` as a file when `<link rel="canonical" href="/">` is processed.
        return html.replace('rel="canonical" href="/"', `rel="canonical" href="${canonicalToken}"`)
      },
    },
    closeBundle() {
      if (!outDir) return
      const indexPath = resolve(outDir, 'index.html')
      if (existsSync(indexPath)) {
        const restored = readFileSync(indexPath, 'utf8').replace(
          `rel="canonical" href="${canonicalToken}"`,
          'rel="canonical" href="/"',
        )
        const baseHtml = rewriteSeoHtml(restored, siteUrl)
        writeFileSync(indexPath, baseHtml, 'utf8')
        if (landingChunk) {
          const preloads = [
            `<link rel="modulepreload" crossorigin href="/${escapeHtml(landingChunk)}">`,
            ...landingStyles.map(file => `<link rel="preload" as="style" href="/${escapeHtml(file)}">`),
          ]
          if (mobileHero && compactHero) {
            const srcset = `/${escapeHtml(compactHero)} 640w, /${escapeHtml(mobileHero)} 852w`
            preloads.push(`<link rel="preload" as="image" media="(max-width: 600px)" imagesrcset="${srcset}" imagesizes="100vw">`)
          }
          if (heroCyrillicFont) {
            preloads.push(`<link rel="preload" as="font" type="font/woff2" crossorigin media="(max-width: 600px)" href="/${escapeHtml(heroCyrillicFont)}">`)
          }
          writeFileSync(resolve(outDir, 'landing.html'), baseHtml.replace('</head>', `  ${preloads.join('\n    ')}\n  </head>`), 'utf8')
        }
        for (const entry of PUBLIC_ROUTE_SEO_MANIFEST) {
          if (entry.path === '/') continue
          const slug = entry.path.replace(/^\/+|\/+$/g, '')
          const routeDir = resolve(outDir, slug)
          mkdirSync(routeDir, { recursive: true })
          writeFileSync(
            resolve(routeDir, 'index.html'),
            renderRouteSeoHtml(baseHtml, entry, siteUrl),
            'utf8',
          )
        }
      }
      if (!siteUrl) return
      const robotsPath = resolve(outDir, 'robots.txt')
      if (existsSync(robotsPath)) {
        writeFileSync(robotsPath, rewriteRobotsTxt(readFileSync(robotsPath, 'utf8'), siteUrl), 'utf8')
      }
      const sitemapPath = resolve(outDir, 'sitemap.xml')
      if (existsSync(sitemapPath)) {
        writeFileSync(sitemapPath, rewriteSitemapXml(readFileSync(sitemapPath, 'utf8'), siteUrl), 'utf8')
      }
    },
  }
}

const siteUrl = resolveSiteUrl()

export default defineConfig({
  plugins: [seoOriginPlugin(siteUrl)],
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        timeout: 90_000,
        proxyTimeout: 90_000,
      },
    },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          const normalized = id.replaceAll('\\', '/')
          if (
            normalized.includes('node_modules/react/')
            || normalized.includes('node_modules/react-dom/')
            || normalized.includes('node_modules/scheduler/')
          ) {
            return 'react-vendor'
          }
        },
      },
    },
  },
})
