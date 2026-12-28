import type { LegalDocument } from './Legal'
import { routePath, type Route } from './router'

export type RouteSeoMeta = {
  title: string
  description: string
  robots: 'index, follow' | 'noindex, nofollow'
  canonicalPath: string | null
}

export const PUBLIC_SITEMAP_PATHS = [
  '/',
  '/login',
  '/register',
  '/faq',
  '/terms',
  '/privacy',
  '/consent',
  '/cookies',
] as const

export type PublicRouteSeoEntry = {
  path: (typeof PUBLIC_SITEMAP_PATHS)[number]
  title: string
  description: string
}

const DEFAULT_DESCRIPTION =
  'GupkaMentor — AI-native PDLC-тренер и рабочее пространство для продуктовых команд: ИКР, исследования, SMARTER, Lean Canvas, User Story Map, бэклог и спринты.'

const legalSeo: Record<LegalDocument, { title: string; description: string }> = {
  terms: {
    title: 'Пользовательское соглашение · GupkaMentor',
    description:
      'Условия использования сервиса GupkaMentor для продуктовых команд: работа с материалами, конфиденциальность и проверка ответов ИИ-наставника.',
  },
  privacy: {
    title: 'Политика конфиденциальности · GupkaMentor',
    description:
      'Как сервис GupkaMentor обрабатывает данные аккаунта, материалы команды, обращения к LLM API и одноразовые коды почты.',
  },
  consent: {
    title: 'Согласие на обработку персональных данных · GupkaMentor',
    description:
      'Согласие пользователя на обработку имени, email, логина и аватара для работы продуктовых команд в GupkaMentor.',
  },
  cookies: {
    title: 'Файлы cookie и данные браузера · GupkaMentor',
    description:
      'Узнайте, какие cookie использует GupkaMentor, зачем нужна статистика посещений и как разрешить или отключить аналитику в браузере.',
  },
}

const privateDescriptions: Record<
  'dashboard' | 'projects' | 'project-new' | 'onboarding' | 'export' | 'workspace' | 'admin' | 'search' | 'chat' | 'notifications' | 'invite',
  { title: string; description: string }
> = {
  dashboard: {
    title: 'Рабочий центр · GupkaMentor',
    description: 'Ваши задачи, недавние проекты и продолжение работы.',
  },
  projects: {
    title: 'Проекты · GupkaMentor',
    description: 'Список продуктовых проектов команды и переход к демопроекту в GupkaMentor.',
  },
  'project-new': {
    title: 'Создание проекта · GupkaMentor',
    description: 'Запуск нового командного проекта в рабочей среде GupkaMentor.',
  },
  onboarding: {
    title: 'Онбординг · GupkaMentor',
    description: 'Начальная настройка проектного пространства и разбор идеи команды с ИИ-тренером GupkaMentor.',
  },
  export: {
    title: 'Экспорт проекта · GupkaMentor',
    description: 'Печатная и файловая сводка артефактов проекта команды в GupkaMentor.',
  },
  workspace: {
    title: 'ИИ-тренер · GupkaMentor',
    description: 'Рабочее пространство GupkaMentor: артефакты PDLC, материалы исследований, бэклог, спринты и ИИ-тренер.',
  },
  admin: {
    title: 'Администрирование · GupkaMentor',
    description: 'Служебная панель модерации аккаунтов и контроля использования LLM-провайдеров в GupkaMentor.',
  },
  search: {
    title: 'Поиск · GupkaMentor',
    description: 'Поиск по проектам, исследовательским материалам, артефактам и задачам бэклога GupkaMentor.',
  },
  chat: {
    title: 'Свободный чат · GupkaMentor',
    description: 'Личный ИИ-чат GupkaMentor с поддержкой файлов, BYOK и опционального read-only контекста проекта.',
  },
  notifications: {
    title: 'Уведомления · GupkaMentor',
    description: 'Системные объявления и уведомления команды в GupkaMentor.',
  },
  invite: {
    title: 'Приглашение в команду · GupkaMentor',
    description: 'Присоединение участника к проектной команде по пригласительной ссылке GupkaMentor.',
  },
}

/** Определяет заголовок, описание, директиву индексации и чистый canonical-путь для маршрута SPA. */
export function resolveRouteSeo(
  route: Route,
  options?: { projectError?: 'not-found' | 'error' },
): RouteSeoMeta {
  if (options?.projectError === 'not-found') {
    return {
      title: 'Проект не найден · GupkaMentor',
      description: DEFAULT_DESCRIPTION,
      robots: 'noindex, nofollow',
      canonicalPath: null,
    }
  }
  if (options?.projectError === 'error') {
    return {
      title: 'Ошибка загрузки · GupkaMentor',
      description: DEFAULT_DESCRIPTION,
      robots: 'noindex, nofollow',
      canonicalPath: null,
    }
  }

  switch (route.name) {
    case 'home':
      return {
        title: 'GupkaMentor — AI-наставник продуктовой разработки',
        description:
          'AI-наставник для продуктовых команд: от гипотезы и интервью без ПДн к ИКР, SMARTER, Lean Canvas, User Story Map, бэклогу и первому спринту.',
        robots: 'index, follow',
        canonicalPath: '/',
      }
    case 'login':
      return {
        title: 'Вход в GupkaMentor — AI-наставник продуктовой разработки',
        description:
          'Войдите в рабочий кабинет GupkaMentor: ИКР, интервью, SMARTER, Lean Canvas, User Story Map, бэклог и спринты с ИИ-тренером.',
        robots: 'index, follow',
        canonicalPath: '/login',
      }
    case 'register':
      return {
        title: 'Регистрация в GupkaMentor — ИИ-тренер для команд',
        description:
          'Создайте аккаунт в GupkaMentor: доступ по почте, командные проекты и пошаговый AI-наставник по PDLC.',
        robots: 'index, follow',
        canonicalPath: '/register',
      }
    case 'help':
      return {
        title: 'Частые вопросы о доступе и ИИ-тренере · GupkaMentor',
        description:
          'Ответы по работе с GupkaMentor: восстановление пароля, приглашение участников, загрузка обезличенных материалов и проверка цитат ИИ-тренера.',
        robots: 'index, follow',
        canonicalPath: '/faq',
      }
    case 'legal':
      return {
        ...legalSeo[route.document],
        robots: 'index, follow',
        canonicalPath: `/${route.document}`,
      }
    case 'share':
      return { title:'Витрина проекта · GupkaMentor', description:'Просмотр опубликованных разделов проекта.', robots:'noindex, nofollow', canonicalPath:null }
    case 'invite':
      return {
        ...privateDescriptions.invite,
        robots: 'noindex, nofollow',
        canonicalPath: null,
      }
    case 'unknown':
      return {
        title: 'Страница не найдена · GupkaMentor',
        description: DEFAULT_DESCRIPTION,
        robots: 'noindex, nofollow',
        canonicalPath: null,
      }
    default:
      return {
        ...privateDescriptions[route.name],
        robots: 'noindex, nofollow',
        canonicalPath: routePath(route),
      }
  }
}

const PUBLIC_ROUTE_MAP: ReadonlyArray<readonly [Route, (typeof PUBLIC_SITEMAP_PATHS)[number]]> = [
  [{ name: 'home' }, '/'],
  [{ name: 'login' }, '/login'],
  [{ name: 'register' }, '/register'],
  [{ name: 'help' }, '/faq'],
  [{ name: 'legal', document: 'terms' }, '/terms'],
  [{ name: 'legal', document: 'privacy' }, '/privacy'],
  [{ name: 'legal', document: 'consent' }, '/consent'],
  [{ name: 'legal', document: 'cookies' }, '/cookies'],
]

/** Единый манифест SEO-метаданных публичных маршрутов для сборки Vite и тестов. */
export const PUBLIC_ROUTE_SEO_MANIFEST: readonly PublicRouteSeoEntry[] = PUBLIC_ROUTE_MAP.map(
  ([route, path]) => {
    const meta = resolveRouteSeo(route)
    return { path, title: meta.title, description: meta.description }
  },
)

function upsertMeta(doc: Document, attrName: 'name' | 'property', attrValue: string, content: string): void {
  let tag = doc.head.querySelector(`meta[${attrName}="${attrValue}"]`)
  if (!tag) {
    tag = doc.createElement('meta')
    tag.setAttribute(attrName, attrValue)
    doc.head.appendChild(tag)
  }
  tag.setAttribute('content', content)
}

function upsertCanonical(doc: Document, href: string | null): void {
  const existing = doc.head.querySelector('link[rel="canonical"]')
  if (!href) {
    existing?.remove()
    return
  }
  const link = existing ?? doc.createElement('link')
  if (!existing) {
    link.setAttribute('rel', 'canonical')
    doc.head.appendChild(link)
  }
  link.setAttribute('href', href)
}

function removeMeta(doc: Document, attrName: 'name' | 'property', attrValue: string): void {
  doc.head.querySelector(`meta[${attrName}="${attrValue}"]`)?.remove()
}

export const FAQ_JSONLD_SCRIPT_ID = 'gupkamentor-faq-jsonld'

export type FaqJsonLdItem = {
  question: string
  answer: string
}

/** Сериализует JSON-LD с безопасным экранированием HTML-тегов и разделителей строк JS. */
export function serializeJsonLd(payload: unknown): string {
  return (JSON.stringify(payload) ?? 'null')
    .replaceAll('<', '\\u003c')
    .replaceAll('\u2028', '\\u2028')
    .replaceAll('\u2029', '\\u2029')
}

/** Строит объект структурированных данных schema.org FAQPage по видимым вопросам /faq. */
export function buildFaqPageJsonLd(items: readonly FaqJsonLdItem[]) {
  return {
    '@context': 'https://schema.org',
    '@type': 'FAQPage',
    mainEntity: items.map(item => ({
      '@type': 'Question',
      name: item.question,
      acceptedAnswer: {
        '@type': 'Answer',
        text: item.answer,
      },
    })),
  }
}

/** Синхронизирует JSON-LD FAQPage в DOM и удаляет тег при уходе со страницы или при null. */
export function syncFaqJsonLd(
  items: readonly FaqJsonLdItem[] | null,
  doc?: Document,
): () => void {
  const targetDoc = doc ?? (typeof document !== 'undefined' ? document : undefined)
  if (!targetDoc) return () => {}

  const selector = `script#${FAQ_JSONLD_SCRIPT_ID}`
  const removeTag = () => {
    targetDoc.head.querySelector(selector)?.remove()
  }

  if (!items || items.length === 0) {
    removeTag()
    return removeTag
  }

  const existing = targetDoc.head.querySelector(selector)
  const script = existing ?? targetDoc.createElement('script')
  script.setAttribute('type', 'application/ld+json')
  if (!existing) {
    script.setAttribute('id', FAQ_JSONLD_SCRIPT_ID)
    targetDoc.head.appendChild(script)
  }
  script.textContent = serializeJsonLd(buildFaqPageJsonLd(items))

  return removeTag
}

/** Синхронизирует title, description, robots, OpenGraph/Twitter и canonical в DOM при навигации. */
export function applyDocumentSeo(meta: RouteSeoMeta, doc?: Document, origin?: string): void {
  const targetDoc = doc ?? (typeof document !== 'undefined' ? document : undefined)
  if (!targetDoc) return

  const resolvedOrigin =
    origin ??
    (typeof window !== 'undefined' && window.location?.origin && window.location.origin !== 'null'
      ? window.location.origin
      : '')

  targetDoc.title = meta.title
  upsertMeta(targetDoc, 'name', 'description', meta.description)
  upsertMeta(targetDoc, 'name', 'robots', meta.robots)
  upsertMeta(targetDoc, 'property', 'og:title', meta.title)
  upsertMeta(targetDoc, 'property', 'og:description', meta.description)
  upsertMeta(targetDoc, 'name', 'twitter:title', meta.title)
  upsertMeta(targetDoc, 'name', 'twitter:description', meta.description)

  if (resolvedOrigin) {
    for (const [attrName, attrValue] of [
      ['property', 'og:image'],
      ['name', 'twitter:image'],
    ] as const) {
      const existing = targetDoc.head.querySelector(`meta[${attrName}="${attrValue}"]`)?.getAttribute('content') ?? '/og-cover.png'
      if (existing.startsWith('/')) {
        upsertMeta(targetDoc, attrName, attrValue, `${resolvedOrigin}/og-cover.png`)
      }
    }
  }

  if (meta.canonicalPath) {
    const href = resolvedOrigin ? `${resolvedOrigin}${meta.canonicalPath}` : meta.canonicalPath
    upsertCanonical(targetDoc, href)
    upsertMeta(targetDoc, 'property', 'og:url', href)
  } else {
    upsertCanonical(targetDoc, null)
    removeMeta(targetDoc, 'property', 'og:url')
  }
}
