export type NavItem = {
  label: string
  href: string
}

export type HeroNotice = {
  id: string
  tone: 'green' | 'sky' | 'amber'
  title: string
  meta: string
}

export type EditorialColumn = {
  id: string
  lead: string
  body: string
}

export type FaqItem = {
  id: string
  question: string
  answer: string
}

export type FooterLink = {
  label: string
  href: string
}

export type DiscoveryCapsule = {
  id: string
  word: string
  row: number
  startCol: number
  length: number
  note: string
}

export const LANDING_NAV_ITEMS: readonly NavItem[] = [
  { label: 'Песочница', href: '#demo' },
  { label: 'Этапы', href: '#stages' },
  { label: 'Возможности', href: '#features' },
  { label: 'FAQ', href: '#faq' },
]

export const HERO_COPY = {
  title: 'От первых интервью до плана спринта',
  support:
    'Загрузите материалы исследования. GupkaMentor поможет сформулировать гипотезу, собрать задачи и оценить объём работы. Каждый черновик вы проверите сами.',
  primaryCta: 'Начать проект',
  secondaryCta: 'Попробовать песочницу',
  scrollPill: 'Пример проекта · 7 разделов PDLC',
} as const

export const HERO_NOTICES: readonly HeroNotice[] = [
  {
    id: 'pii',
    tone: 'green',
    title: 'Контакты в примере замаскированы',
    meta: 'Распознанные email, телефоны и номера документов скрываются',
  },
  {
    id: 'smarter',
    tone: 'sky',
    title: 'Черновик SMARTER готов к проверке',
    meta: '7 критериев со ссылками на M01–M04',
  },
  {
    id: 'sprint',
    tone: 'amber',
    title: 'Спринт 1 (пример) · 36 из 40 ч',
    meta: '5 задач готовы к старту после проверки',
  },
]

export const EDITORIAL_COLUMNS: readonly EditorialColumn[] = [
  {
    id: 'context',
    lead: 'Помнит контекст проекта.',
    body: 'От гипотезы и интервью до карты историй и задач спринта все решения остаются в одном рабочем пространстве.',
  },
  {
    id: 'citations',
    lead: 'Опирается на ваши материалы.',
    body: 'Наставник может подкрепить выводы цитатами из базы знаний, а перед сохранением всегда ждёт вашего подтверждения.',
  },
  {
    id: 'byok',
    lead: 'Работает с вашим провайдером.',
    body: 'Подключайте OpenAI-совместимый API или свой ключ в браузере. Экспортируйте проект в Markdown, JSON или ZIP.',
  },
]

export const DISCOVERY_GRID_COLS = 18
export const DISCOVERY_GRID_ROWS = 7

/**
 * 18x7 матрица заглавных букв со всеми 9 реальными терминами GupkaMentor.
 * Каждый элемент DISCOVERY_CAPSULES точно совпадает с индексами row/startCol/length.
 */
export const DISCOVERY_GRID_LINES: readonly string[] = [
  'БВАМТЮГЖЭЛПЩКНЗЙОФ',
  'АИКРМПЛОВИНТЕРВЬЮД',
  'ТЖЮSMARTERИГЩFTS5У',
  'ЛCANVASРЩНБЭКЛОГПМ',
  'ДЦШКSTORY MAPОЮЯЗТ',
  'ГСПРИНТЭФХУBYOKВМН',
  'РЗПХЮЛЖЯБШТМОАЕИУФ',
]

export const DISCOVERY_CAPSULES: readonly DiscoveryCapsule[] = [
  { id: 'ikr', word: 'ИКР', row: 1, startCol: 1, length: 3, note: 'Идеальный конечный результат' },
  { id: 'interview', word: 'ИНТЕРВЬЮ', row: 1, startCol: 9, length: 8, note: 'Разбор записей и маскировка контактов' },
  { id: 'smarter', word: 'SMARTER', row: 2, startCol: 3, length: 7, note: 'Цель с проверкой 7 критериев' },
  { id: 'fts5', word: 'FTS5', row: 2, startCol: 13, length: 4, note: 'Полнотекстовый поиск по материалам' },
  { id: 'canvas', word: 'CANVAS', row: 3, startCol: 1, length: 6, note: 'Lean Canvas на одном экране' },
  { id: 'backlog', word: 'БЭКЛОГ', row: 3, startCol: 10, length: 6, note: 'Задачи с оценкой и приоритетом' },
  { id: 'story-map', word: 'STORY MAP', row: 4, startCol: 4, length: 9, note: 'Карта пользовательских историй' },
  { id: 'sprint', word: 'СПРИНТ', row: 5, startCol: 1, length: 6, note: 'План шагов под ёмкость команды' },
  { id: 'byok', word: 'BYOK', row: 5, startCol: 11, length: 4, note: 'Свой ключ и провайдер LLM' },
]

export const FAQ_ITEMS: readonly FaqItem[] = [
  {
    id: 'privacy',
    question: 'Как защищаются данные и персональные сведения?',
    answer:
      'Перед отправкой модели GupkaMentor маскирует распознанные телефоны, адреса электронной почты и номера документов метками [REDACTED_EMAIL] и [REDACTED_PHONE]. Проверьте материалы перед загрузкой: ФИО и редкие формулировки лучше обезличить заранее. Проекты хранятся в SQLite в режиме WAL без сторонних рекламных трекеров.',
  },
  {
    id: 'control',
    question: 'Кто принимает решения — ИИ или команда?',
    answer:
      'Команда всегда остаётся владельцем документа. ИИ-наставник готовит черновики и предлагает правки со ссылками на конкретные материалы базы знаний. Раздел обновится только после того, как вы проверите предложение и нажмёте «Применить».',
  },
  {
    id: 'formats',
    question: 'Какие форматы документов можно загрузить?',
    answer:
      'Поддерживаются файлы .md, .txt, .pdf и .docx размером до 1,5 МБ. Сервис аккуратно извлекает текст и таблицы, определяет кодировку UTF-8 или cp1251 и индексирует материалы в SQLite FTS5 с учётом замены «ё» на «е».',
  },
  {
    id: 'byok',
    question: 'Как работает подключение своей LLM (BYOK)?',
    answer:
      'Можно использовать провайдера, настроенного на сервере, или указать собственный OpenAI-совместимый API-ключ и адрес модели (например, Cloud.ru или OpenRouter). Соединения проходят по HTTPS с проверкой адреса против SSRF-запросов.',
  },
  {
    id: 'export',
    question: 'Как забрать результаты работы из системы?',
    answer:
      'В любой момент проект выгружается в формате Markdown, структурированного JSON или единого ZIP-архива. В экспорт попадают все 7 разделов PDLC и очищенные сводки, готовые для передачи команде или публикации во внутренней базе знаний.',
  },
]

export const FOOTER_PRODUCT_LINKS: readonly FooterLink[] = [
  { label: 'Начать проект', href: '/register' },
  { label: 'Войти', href: '/login' },
  { label: 'Вопросы и ответы', href: '/faq' },
]

export const FOOTER_LEGAL_LINKS: readonly FooterLink[] = [
  { label: 'Условия использования', href: '/terms' },
  { label: 'Политика конфиденциальности', href: '/privacy' },
  { label: 'Согласие на обработку', href: '/consent' },
  { label: 'Файлы cookie', href: '/cookies' },
]

export const FOOTER_SECURITY_NOTE = 'Маскировка распознанных ПДн · SQLite WAL · без сторонних трекеров'
