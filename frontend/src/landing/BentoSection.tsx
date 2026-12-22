import { useSequence } from './useSequence'
import { ProductExamples } from './ProductExamples'
import { type JSX, type PointerEvent, useRef, useState } from 'react'
import { AnimatePresence, motion, useMotionValue, useReducedMotion, useSpring } from 'motion/react'
import {
  Download,
  FileText,
  KeyRound,
  Quote,
  Search,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import bentoMeadowImg from './assets/bento-meadow.webp'
import bentoHorizonImg from './assets/bento-horizon.webp'
import './interactive.css'

type KnowledgeChipId = 'import' | 'fts5' | 'pii' | 'memory' | 'citations'
type ProviderChipId = 'byok' | 'export'

const CHIP_ICONS = {
  import: FileText, fts5: Search, pii: ShieldCheck, memory: Sparkles, citations: Quote,
  byok: KeyRound, export: Download,
}

const IMPORT_DELAYS = [700, 950] as const

const KNOWLEDGE_CHIPS: Array<{ id: KnowledgeChipId; label: string }> = [
  { id: 'import', label: 'PDF / DOCX' },
  { id: 'fts5', label: 'SQLite FTS5' },
  { id: 'pii', label: 'Маскировка ПДн' },
  { id: 'memory', label: 'Память проекта' },
  { id: 'citations', label: 'Цитаты M01–M14' },
]

const KNOWLEDGE_STATUS: Record<KnowledgeChipId, string> = {
  import: 'Файлы обработаны',
  fts5: 'Поиск по материалам включён',
  pii: 'Контакты замаскированы',
  memory: 'Контекст проекта обновлён',
  citations: 'Источники найдены',
}

const PROVIDER_CHIPS: Array<{ id: ProviderChipId; label: string }> = [
  { id: 'byok', label: 'Свой ключ' },
  { id: 'export', label: 'MD / JSON / ZIP' },
]

function renderKnowledgePreview(active: KnowledgeChipId): JSX.Element {
  switch (active) {
    case 'import':
      return (
        <>
          <div className="gm-bento-preview-head">
            <span>Безопасный импорт материалов</span>
            <span className="gm-bento-preview-mono">≤ 1.5 MiB</span>
          </div>
          <div className="gm-bento-rows">
            <div className="gm-bento-row">
              <span className="gm-bento-row-main">
                <FileText size={14} aria-hidden="true" />
                <span className="gm-bento-row-text">интервью-март.pdf · 14 стр.</span>
              </span>
              <span className="gm-bento-ok-pill">UTF-8</span>
            </div>
            <div className="gm-bento-row">
              <span className="gm-bento-row-main">
                <FileText size={14} aria-hidden="true" />
                <span className="gm-bento-row-text">требования.docx · таблицы</span>
              </span>
              <span className="gm-bento-ok-pill">разобрано</span>
            </div>
            <div className="gm-bento-row">
              <span className="gm-bento-row-main">
                <ShieldCheck size={14} aria-hidden="true" />
                <span className="gm-bento-row-text">Поддержка .md, .txt, cp1251 → UTF-8</span>
              </span>
              <span className="gm-bento-preview-mono">фильтр ПДн</span>
            </div>
          </div>
        </>
      )
    case 'fts5':
      return (
        <>
          <div className="gm-bento-preview-head">
            <span>Мгновенный поиск SQLite FTS5</span>
            <span className="gm-bento-preview-mono">ё → е</span>
          </div>
          <div className="gm-bento-rows">
            <div className="gm-bento-row">
              <span className="gm-bento-row-main">
                <Search size={14} aria-hidden="true" />
                <span className="gm-bento-row-text">
                  Запрос: «отмена подписки<span className="gm-bento-caret" aria-hidden="true">|</span>»
                </span>
              </span>
              <span className="gm-bento-ok-pill">2 совпадения</span>
            </div>
            <div className="gm-bento-row">
              <span className="gm-bento-row-text">
                «Забыл про продление <span className="gm-bento-mark">подписки</span> после пробного периода»
              </span>
              <span className="gm-bento-preview-mono">M01</span>
            </div>
            <div className="gm-bento-row">
              <span className="gm-bento-row-text">
                «Удобнее, если статус <span className="gm-bento-mark">подписки</span> виден за 3 дня»
              </span>
              <span className="gm-bento-preview-mono">M04</span>
            </div>
          </div>
        </>
      )
    case 'pii':
      return (
        <>
          <div className="gm-bento-preview-head">
            <span>Маскировка распознанных ПДн (пример)</span>
            <span className="gm-bento-preview-mono">до промпта</span>
          </div>
          <div className="gm-bento-redact-box">
            <div className="gm-bento-redact-col">
              <div className="gm-bento-preview-mono" style={{ marginBottom: 4 }}>Исходная заметка</div>
              <div>
                Клиент попросил прислать чек на <em>demo-user@example.test</em> и позвонить на{' '}
                <em>+7 900 000-00-00</em>.
              </div>
            </div>
            <div className="gm-bento-redact-col">
              <div className="gm-bento-preview-mono" style={{ marginBottom: 4 }}>После маскировки</div>
              <div>
                Клиент попросил прислать чек на <span className="gm-bento-token">[REDACTED_EMAIL]</span> и позвонить на{' '}
                <span className="gm-bento-token">[REDACTED_PHONE]</span>.
              </div>
            </div>
          </div>
        </>
      )
    case 'memory':
      return (
        <>
          <div className="gm-bento-preview-head">
            <span>Память проекта и сжатие истории</span>
            <span className="gm-bento-preview-mono">30 пар истории</span>
          </div>
          <div className="gm-bento-rows">
            <div className="gm-bento-row">
              <span className="gm-bento-row-main">
                <Sparkles size={14} aria-hidden="true" />
                <span className="gm-bento-row-text">Цель MVP: снизить забытые автопродления</span>
              </span>
              <span className="gm-bento-ok-pill">факт</span>
            </div>
            <div className="gm-bento-row">
              <span className="gm-bento-row-main">
                <Sparkles size={14} aria-hidden="true" />
                <span className="gm-bento-row-text">Ограничение: без хранения номеров карт</span>
              </span>
              <span className="gm-bento-ok-pill">правило</span>
            </div>
            <div className="gm-bento-row">
              <span className="gm-bento-row-text">Ранние сообщения свёрнуты в краткую сводку решений</span>
              <span className="gm-bento-preview-mono">актуально</span>
            </div>
          </div>
        </>
      )
    case 'citations':
      return (
        <>
          <div className="gm-bento-preview-head">
            <span>Сверка цитат с источниками</span>
            <span className="gm-bento-preview-mono">M01–M14</span>
          </div>
          <div className="gm-bento-rows">
            <div className="gm-bento-row">
              <span className="gm-bento-row-main">
                <Quote size={14} aria-hidden="true" />
                <span className="gm-bento-row-text">M02 · абз. 3 — срок напоминания</span>
              </span>
              <span className="gm-bento-ok-pill">проверено</span>
            </div>
            <div className="gm-bento-row">
              <span className="gm-bento-row-main">
                <Quote size={14} aria-hidden="true" />
                <span className="gm-bento-row-text">M04 · абз. 1 — сценарий годовой оплаты</span>
              </span>
              <span className="gm-bento-ok-pill">проверено</span>
            </div>
            <div className="gm-bento-row">
              <span className="gm-bento-row-text">Каждый вывод ИИ указывает точную карточку материала</span>
              <span className="gm-bento-preview-mono">без догадок</span>
            </div>
          </div>
        </>
      )
  }
}

function renderProviderPreview(active: ProviderChipId): JSX.Element {
  if (active === 'byok') {
    return (
      <>
        <div className="gm-bento-preview-head">
          <span>Гибридный BYOK</span>
          <span className="gm-bento-preview-mono">Только HTTPS</span>
        </div>
        <div className="gm-bento-rows">
          <div className="gm-bento-row">
            <span className="gm-bento-row-main">
              <ShieldCheck size={14} aria-hidden="true" />
              <span className="gm-bento-row-text">Адрес провайдера проверен</span>
            </span>
            <span className="gm-bento-ok-pill">вкл</span>
          </div>
          <div className="gm-bento-row">
            <span className="gm-bento-row-main">
              <KeyRound size={14} aria-hidden="true" />
              <span className="gm-bento-row-text">Ключ хранится только в браузере</span>
            </span>
            <span className="gm-bento-ok-pill">без БД</span>
          </div>
        </div>
      </>
    )
  }

  return (
    <>
      <div className="gm-bento-preview-head">
        <span>Пакет экспорта проекта</span>
        <span className="gm-bento-preview-mono">1 клик</span>
      </div>
      <div className="gm-bento-rows">
        <div className="gm-bento-row">
          <span className="gm-bento-row-main">
            <Download size={14} aria-hidden="true" />
            <span className="gm-bento-row-text">Сканер подписок.zip · 7/7</span>
          </span>
          <span className="gm-bento-ok-pill">ZIP</span>
        </div>
        <div className="gm-bento-row">
          <span className="gm-bento-row-main">
            <FileText size={14} aria-hidden="true" />
            <span className="gm-bento-row-text">project-export.md · с маскировкой</span>
          </span>
          <span className="gm-bento-preview-mono">MD</span>
        </div>
        <div className="gm-bento-row">
          <span className="gm-bento-row-main">
            <FileText size={14} aria-hidden="true" />
            <span className="gm-bento-row-text">snapshot.json · UTF-8</span>
          </span>
          <span className="gm-bento-preview-mono">JSON</span>
        </div>
      </div>
    </>
  )
}

export function BentoSection(): JSX.Element {
  const prefersReducedMotion = useReducedMotion()
  const processing = useSequence(IMPORT_DELAYS)
  const [knowledgeTab, setKnowledgeTab] = useState<KnowledgeChipId>('import')
  const [providerTab, setProviderTab] = useState<ProviderChipId>('byok')
  const cardRef = useRef<HTMLDivElement | null>(null)
  const sheenRef = useRef<HTMLSpanElement | null>(null)
  const rectRef = useRef<DOMRect | null>(null)
  const rafRef = useRef<number | null>(null)
  const tiltX = useMotionValue(0)
  const tiltY = useMotionValue(0)
  const smoothRotateX = useSpring(tiltX, { stiffness: 220, damping: 24 })
  const smoothRotateY = useSpring(tiltY, { stiffness: 220, damping: 24 })

  const handleCardPointerEnter = () => {
    if (cardRef.current) rectRef.current = cardRef.current.getBoundingClientRect()
  }

  const handleCardPointerLeave = () => {
    rectRef.current = null
    if (sheenRef.current) sheenRef.current.style.transform = ''
    tiltX.set(0)
    tiltY.set(0)
    if (rafRef.current !== null && typeof window !== 'undefined') {
      window.cancelAnimationFrame(rafRef.current)
      rafRef.current = null
    }
  }

  const handleCardPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (event.pointerType === 'touch' || prefersReducedMotion || !sheenRef.current || typeof window === 'undefined') return
    const rect = rectRef.current ?? cardRef.current?.getBoundingClientRect() ?? null
    if (!rect || !rect.width || !rect.height) return
    rectRef.current = rect
    const nx = (event.clientX - rect.left) / rect.width - 0.5
    const ny = (event.clientY - rect.top) / rect.height - 0.5
    tiltX.set(-ny * 8)
    tiltY.set(nx * 9)
    const x = nx * rect.width
    const y = ny * rect.height
    if (rafRef.current !== null) return
    rafRef.current = window.requestAnimationFrame(() => {
      rafRef.current = null
      if (sheenRef.current) {
        sheenRef.current.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0)`
      }
    })
  }

  const transition = prefersReducedMotion ? { duration: 0 } : { duration: 0.2, ease: [0.22, 1, 0.36, 1] as const }

  return (
    <>
      <div className="gm-bento-grid">
        {/* Левая карточка: база знаний с защитой ПДн */}
        <article className="gm-bento-card">
          <div className="gm-bento-head">
            <h3 className="gm-bento-title">
              Исследования в одном месте.{' '}
              <span className="gm-bento-title-muted">Источники под рукой.</span>
            </h3>
            <p className="gm-bento-desc">
              Загружайте интервью и спецификации, ищите по ним через FTS5 и проверяйте каждый вывод по исходным цитатам.
            </p>
            <div className="gm-bento-chips" role="group" aria-label="Возможности базы знаний">
              {KNOWLEDGE_CHIPS.map((chip) => {
                const Icon = CHIP_ICONS[chip.id]
                const active = knowledgeTab === chip.id
                return (
                  <button
                    key={chip.id}
                    type="button"
                    className="gm-bento-chip"
                    aria-pressed={active}
                    onClick={() => { processing.finish(); setKnowledgeTab(chip.id) }}
                  >
                    {active ? (
                      <motion.span
                        layoutId="gm-bento-left-chip"
                        className="gm-bento-chip-pill"
                        transition={
                          prefersReducedMotion
                            ? { duration: 0 }
                            : { type: 'spring', stiffness: 460, damping: 34 }
                        }
                      />
                    ) : null}
                    <span className="gm-bento-chip-label"><Icon size={13} aria-hidden="true" />{chip.label}</span>
                  </button>
                )
              })}
            </div>
          </div>

          <div className="gm-bento-stage">
            <img
              src={bentoMeadowImg}
              alt=""
              width={614}
              height={846}
              loading="lazy"
              className="gm-bento-bg gm-bento-bg-meadow"
            />
            <span className="gm-bento-scrim" aria-hidden="true" />
            <div className="gm-bento-preview">
              <div ref={processing.ref} className="gm-bento-live-status" role="status">
                <span className="gm-bento-live-dot" aria-hidden="true" />
                <motion.span
                  key={knowledgeTab + processing.step}
                  initial={prefersReducedMotion ? false : { opacity: 0, y: 4 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={transition}
                >
                  {['Читаю три документа…', 'Обновляю индекс FTS5…'][processing.step] ?? KNOWLEDGE_STATUS[knowledgeTab]}
                </motion.span>
              </div>
              <AnimatePresence mode="wait">
                <motion.div
                  key={knowledgeTab}
                  initial={prefersReducedMotion ? false : { opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={prefersReducedMotion ? undefined : { opacity: 0, y: -4 }}
                  transition={transition}
                >
                  {renderKnowledgePreview(knowledgeTab)}
                </motion.div>
              </AnimatePresence>
            </div>
          </div>
        </article>

        {/* Правая карточка: свой провайдер и экспорт */}
        <article className="gm-bento-card">
          <div className="gm-bento-head">
            <h3 className="gm-bento-title">
              Своя модель.{' '}
              <span className="gm-bento-title-muted">Свои данные.</span>
            </h3>
            <p className="gm-bento-desc">
              Подключите свой API-ключ или используйте модель сервера. Выгрузите проект целиком.
            </p>
            <div className="gm-bento-chips" role="group" aria-label="Настройка провайдера и экспорт">
              {PROVIDER_CHIPS.map((chip) => {
                const Icon = CHIP_ICONS[chip.id]
                const active = providerTab === chip.id
                return (
                  <button
                    key={chip.id}
                    type="button"
                    className="gm-bento-chip"
                    aria-pressed={active}
                    onClick={() => setProviderTab(chip.id)}
                  >
                    {active ? (
                      <motion.span
                        layoutId="gm-bento-right-chip"
                        className="gm-bento-chip-pill"
                        transition={
                          prefersReducedMotion
                            ? { duration: 0 }
                            : { type: 'spring', stiffness: 460, damping: 34 }
                        }
                      />
                    ) : null}
                    <span className="gm-bento-chip-label"><Icon size={13} aria-hidden="true" />{chip.label}</span>
                  </button>
                )
              })}
            </div>
          </div>

          <div className="gm-bento-stage gm-bento-stage-right">
            <img
              src={bentoHorizonImg}
              alt=""
              width={614}
              height={846}
              loading="lazy"
              className="gm-bento-bg gm-bento-bg-sunset"
            />
            <span className="gm-bento-scrim" aria-hidden="true" />

            <div className="gm-provider-perspective">
              <motion.div
                ref={cardRef}
                className="gm-provider-card"
                style={
                  prefersReducedMotion
                    ? undefined
                    : { rotateX: smoothRotateX, rotateY: smoothRotateY, transformStyle: 'preserve-3d' }
                }
                onPointerEnter={handleCardPointerEnter}
                onPointerLeave={handleCardPointerLeave}
                onPointerCancel={handleCardPointerLeave}
                onPointerMove={handleCardPointerMove}
              >
                <span ref={sheenRef} className="gm-provider-sheen" aria-hidden="true" />
                <div className="gm-provider-top">
                  <span className="gm-provider-brand">GupkaMentor</span>
                  <span className="gm-provider-stream">Поток SSE</span>
                </div>
                <div className="gm-provider-bottom">
                  <div className="gm-provider-meta">
                    <span className="gm-provider-sub">Совместим с API OpenAI</span>
                    <span className="gm-provider-hosts">Cloud.ru / OpenRouter</span>
                  </div>
                  <svg
                    className="gm-provider-chip-svg"
                    viewBox="0 0 36 28"
                    fill="none"
                    aria-hidden="true"
                  >
                    <rect x="1" y="1" width="34" height="26" rx="5" stroke="rgba(255,255,255,0.45)" strokeWidth="1.2" fill="rgba(255,255,255,0.08)" />
                    <path d="M12 1V27M24 1V27M1 10H12M24 10H35M1 18H12M24 18H35" stroke="rgba(255,255,255,0.35)" strokeWidth="1" />
                    <rect x="13" y="9" width="10" height="10" rx="2" stroke="rgba(255,255,255,0.5)" strokeWidth="1" />
                  </svg>
                </div>
              </motion.div>
            </div>

            <div className="gm-bento-preview">
              <div className="gm-bento-progress-track" aria-hidden="true">
                <motion.div
                  key={`prog-${providerTab}`}
                  className="gm-bento-progress-fill"
                  initial={prefersReducedMotion ? false : { scaleX: 0 }}
                  viewport={{ once: true }}
                  whileInView={{ scaleX: providerTab === 'export' ? 1 : 0.72 }}
                  transition={prefersReducedMotion ? { duration: 0 } : { duration: 0.55, ease: [0.23, 1, 0.32, 1] }}
                />
              </div>
              <AnimatePresence mode="wait">
                <motion.div
                  key={providerTab}
                  initial={prefersReducedMotion ? false : { opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={prefersReducedMotion ? undefined : { opacity: 0, y: -4 }}
                  transition={transition}
                >
                  {renderProviderPreview(providerTab)}
                </motion.div>
              </AnimatePresence>
            </div>
          </div>
        </article>
      </div>
      <ProductExamples />
    </>
  )
}
