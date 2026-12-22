import { type JSX, type PointerEvent, useRef, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import {
  Download,
  FileText,
  KeyRound,
  Quote,
  Search,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import coastalMeadowImg from './assets/coastal-meadow.jpg'
import storySunsetImg from './assets/story-sunset.jpg'
import './interactive.css'

type KnowledgeChipId = 'import' | 'fts5' | 'pii' | 'memory' | 'citations'
type ProviderChipId = 'byok' | 'export'

const KNOWLEDGE_CHIPS: Array<{ id: KnowledgeChipId; label: string }> = [
  { id: 'import', label: 'PDF / DOCX' },
  { id: 'fts5', label: 'SQLite FTS5' },
  { id: 'pii', label: 'Маскировка ПДн' },
  { id: 'memory', label: 'Память проекта' },
  { id: 'citations', label: 'Цитаты M01–M14' },
]

const PROVIDER_CHIPS: Array<{ id: ProviderChipId; label: string }> = [
  { id: 'byok', label: 'Hybrid BYOK' },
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
                <span className="gm-bento-row-text">Запрос: «отмена подписки»</span>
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
          <span>Правила Hybrid BYOK</span>
          <span className="gm-bento-preview-mono">HTTPS-only</span>
        </div>
        <div className="gm-bento-rows">
          <div className="gm-bento-row">
            <span className="gm-bento-row-main">
              <ShieldCheck size={14} aria-hidden="true" />
              <span className="gm-bento-row-text">Allowlist хостов против SSRF</span>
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
  const [knowledgeTab, setKnowledgeTab] = useState<KnowledgeChipId>('import')
  const [providerTab, setProviderTab] = useState<ProviderChipId>('byok')
  const cardRef = useRef<HTMLDivElement | null>(null)
  const sheenRef = useRef<HTMLSpanElement | null>(null)
  const rectRef = useRef<DOMRect | null>(null)
  const rafRef = useRef<number | null>(null)

  const handleCardPointerEnter = () => {
    if (cardRef.current) rectRef.current = cardRef.current.getBoundingClientRect()
  }

  const handleCardPointerLeave = () => {
    rectRef.current = null
    if (rafRef.current !== null && typeof window !== 'undefined') {
      window.cancelAnimationFrame(rafRef.current)
      rafRef.current = null
    }
  }

  const handleCardPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (prefersReducedMotion || !sheenRef.current || typeof window === 'undefined') return
    const rect = rectRef.current ?? cardRef.current?.getBoundingClientRect() ?? null
    if (!rect || !rect.width || !rect.height) return
    rectRef.current = rect
    const x = event.clientX - rect.left - rect.width * 0.5
    const y = event.clientY - rect.top - rect.height * 0.5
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
    <div className="gm-bento-grid">
      {/* Левая карточка: база знаний с защитой ПДн */}
      <article className="gm-bento-card">
        <div className="gm-bento-head">
          <h3 className="gm-bento-title">
            База знаний с защитой ПДн,{' '}
            <span className="gm-bento-title-muted">на которую опирается агент.</span>
          </h3>
          <p className="gm-bento-desc">
            Загружайте интервью и спецификации, ищите по ним через FTS5 и проверяйте каждый вывод по исходным цитатам.
          </p>
          <div className="gm-bento-chips" role="group" aria-label="Возможности базы знаний">
            {KNOWLEDGE_CHIPS.map((chip) => {
              const active = knowledgeTab === chip.id
              return (
                <button
                  key={chip.id}
                  type="button"
                  className="gm-bento-chip"
                  aria-pressed={active}
                  onClick={() => setKnowledgeTab(chip.id)}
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
                  <span className="gm-bento-chip-label">{chip.label}</span>
                </button>
              )
            })}
          </div>
        </div>

        <div className="gm-bento-stage">
          <img
            src={coastalMeadowImg}
            alt="Светлый утренний луг с небом как фон демонстрации базы знаний"
            width={1152}
            height={648}
            loading="lazy"
            className="gm-bento-bg gm-bento-bg-meadow"
          />
          <span className="gm-bento-scrim" aria-hidden="true" />
          <div className="gm-bento-preview">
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
            Свой провайдер.{' '}
            <span className="gm-bento-title-muted">Экспорт в 1 клик.</span>
          </h3>
          <p className="gm-bento-desc">
            Подключайте OpenAI-совместимый API и выгружайте весь проект в открытые форматы.
          </p>
          <div className="gm-bento-chips" role="group" aria-label="Настройка провайдера и экспорт">
            {PROVIDER_CHIPS.map((chip) => {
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
                  <span className="gm-bento-chip-label">{chip.label}</span>
                </button>
              )
            })}
          </div>
        </div>

        <div className="gm-bento-stage gm-bento-stage-right">
          <img
            src={storySunsetImg}
            alt="Тёплое закатное небо за карточкой подключения LLM-провайдера"
            width={672}
            height={756}
            loading="lazy"
            className="gm-bento-bg gm-bento-bg-sunset"
          />
          <span className="gm-bento-scrim" aria-hidden="true" />

          <div
            ref={cardRef}
            className="gm-provider-card"
            onPointerEnter={handleCardPointerEnter}
            onPointerLeave={handleCardPointerLeave}
            onPointerMove={handleCardPointerMove}
          >
            <span ref={sheenRef} className="gm-provider-sheen" aria-hidden="true" />
            <div className="gm-provider-top">
              <span className="gm-provider-brand">GupkaMentor · OpenAI-compat</span>
              <span className="gm-provider-stream">SSE · token stream</span>
            </div>
            <div className="gm-provider-bottom">
              <div className="gm-provider-meta">
                <span className="gm-provider-sub">HTTPS · allowlist</span>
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
          </div>

          <div className="gm-bento-preview">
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
  )
}
