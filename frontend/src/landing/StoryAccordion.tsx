import { useSequence } from './useSequence'
import { type JSX, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { ArrowDownRight, CheckCircle2, Loader2, Sparkles } from 'lucide-react'
import stageDiscoveryImg from './assets/stage-discovery.webp'
import stageDesignImg from './assets/stage-design.webp'
import stageDeliveryImg from './assets/stage-delivery.webp'
import './interactive.css'

export type StoryAccordionProps = {
  onSelectStage?: (stageId: string) => void
}

type StoryPanelData = {
  id: string
  badge: string
  heading: string
  image: string
  width: number
  height: number
  alt: string
  checklist: string[]
  promptLabel: string
  trainerReply: string
}

const STORY_PANELS: StoryPanelData[] = [
  {
    id: 'research',
    badge: '1 Исследование',
    heading: 'Проверьте гипотезу',
    image: stageDiscoveryImg,
    width: 718,
    height: 724,
    alt: 'Полевой блокнот и бинокль на берегу озера',
    checklist: [
      'Анализ интервью · 12 записей (пример)',
      'Поиск по FTS5 · M01–M04',
      'Контакты в интервью скрыты',
      'Черновик ИКР · готов к правке',
    ],
    promptLabel: 'Собрать план интервью',
    trainerReply:
      'План из 7 открытых вопросов собран без наводящих формулировок. Распознанные email и телефоны маскируются перед отправкой модели.',
  },
  {
    id: 'smarter',
    badge: '2 Прототип',
    heading: 'Выберите функции для первой версии',
    image: stageDesignImg,
    width: 718,
    height: 724,
    alt: 'Модель парусника в залитой солнцем мастерской',
    checklist: [
      'Критерии SMARTER · 7 из 7',
      'Блоки Lean Canvas · заполнены',
      'Карта историй · MVP выделен',
      'Проверка цитат · сверка с M02',
    ],
    promptLabel: 'Проверить критерии SMARTER',
    trainerReply:
      'Целевая метрика измерима (−25% ненужных продлений), срок ограничен 12 неделями, а ключевой довод подтверждён ссылкой на M02.',
  },
  {
    id: 'sprint',
    badge: '3 Разработка',
    heading: 'Запустите первый спринт',
    image: stageDeliveryImg,
    width: 718,
    height: 724,
    alt: 'Парусник выходит в море на закате',
    checklist: [
      'Оценка бэклога · 5 задач',
      'Ёмкость команды · 36 из 40 ч',
      'Резерв на проверку · 4 ч',
      'Экспорт пакета · MD / JSON / ZIP',
    ],
    promptLabel: 'Собрать первый спринт',
    trainerReply:
      'На задачи первого спринта уйдёт 36 часов. Ещё 4 часа оставим на проверку и непредвиденные правки.',
  },
]

export function StoryAccordion({ onSelectStage }: StoryAccordionProps): JSX.Element {
  const prefersReducedMotion = useReducedMotion()
  const [activeIndex, setActiveIndex] = useState(0)
  return (
    <div className="gm-story-row" role="region" aria-label="Три фазы работы в GupkaMentor">
      {STORY_PANELS.map((panel, index) => {
        const isActive = index === activeIndex

        return (
          <motion.article
            layout={!prefersReducedMotion}
            transition={{ layout: { duration: 0.52, ease: [0.22, 1, 0.36, 1] } }}
            key={panel.id}
            className="gm-story-panel"
            data-active={isActive ? 'true' : 'false'}
          >
            <img
              src={panel.image}
              fetchPriority="low"
              alt={panel.alt}
              width={panel.width}
              height={panel.height}
              loading="lazy"
              className="gm-story-bg"
            />
            <span className="gm-story-scrim" aria-hidden="true" />

            <motion.button
              layout="position"
              type="button"
              className="gm-story-head-btn"
              aria-expanded={isActive}
              onClick={() => setActiveIndex(index)}
            >
              <span className="gm-story-badge">{panel.badge}</span>
              <span className="gm-story-heading">{panel.heading}</span>
            </motion.button>

            <AnimatePresence initial={false}>
              {isActive ? (
                <StorySequence key={panel.id} panel={panel} onSelectStage={onSelectStage} />
              ) : null}
            </AnimatePresence>
          </motion.article>
        )
      })}
    </div>
  )
}

const STORY_DELAYS = [450, 1100, 2300, 450, 440, 440, 440] as const

function StorySequence({ panel, onSelectStage }: StoryAccordionProps & { panel: StoryPanelData }) {
  const prefersReducedMotion = useReducedMotion()
  const { ref, step, finish } = useSequence(STORY_DELAYS)
  const [isReplyOpen, setReplyOpen] = useState(false)
  const completed = Math.max(0, step - 3)

  return (
    <motion.div
      ref={ref}
      layout="position"
      className="gm-story-body"
      initial={prefersReducedMotion ? false : { opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      exit={prefersReducedMotion ? undefined : { opacity: 0, y: 8 }}
      transition={prefersReducedMotion ? { duration: 0 } : { duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
    >
      <div className="gm-story-sequence" aria-hidden="true">
        <AnimatePresence>
          {step >= 1 && step < 3 && (
            <motion.div
              key="question"
              className="gm-story-question"
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
            >
              {panel.promptLabel}
            </motion.div>
          )}
          {step === 2 && (
            <motion.div
              key="answer"
              initial={{ opacity: 0, y: 12 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
            >
              {panel.trainerReply}
            </motion.div>
          )}
        </AnimatePresence>
      </div>
      <motion.div
        className="gm-story-glass-card"
        initial={prefersReducedMotion ? false : { opacity: 0, y: 16 }}
        animate={{ opacity: step >= 3 ? 1 : 0, y: step >= 3 ? 0 : 16 }}
        transition={{ duration: prefersReducedMotion ? 0 : 0.32, delay: step === 3 ? 0.17 : 0 }}
        aria-hidden={step < 3}
      >
        <div className="gm-story-card-title">
          <span>Контрольный список этапа</span>
          <span style={{ fontFamily: "var(--gm-font-mono, 'IBM Plex Mono', monospace)", fontSize: 11 }}>
            {completed} / {panel.checklist.length}
          </span>
        </div>
        <ul className="gm-story-checklist">
          {panel.checklist.map((item, itemIdx) => {
            const pending = itemIdx >= completed
            return (
              <motion.li
                key={item}
                className={`gm-story-check-item${pending ? ' is-pending' : ''}`}
                initial={prefersReducedMotion ? false : { opacity: 0, x: -6 }}
                animate={{ opacity: step >= 3 ? 1 : 0, x: step >= 3 ? 0 : -6 }}
                transition={
                  prefersReducedMotion
                    ? { duration: 0 }
                    : { duration: 0.24, delay: itemIdx * 0.08, ease: [0.23, 1, 0.32, 1] }
                }
              >
                {pending ? (
                  <Loader2 size={15} className="gm-story-spinner" aria-hidden="true" />
                ) : (
                  <motion.span
                    className="gm-story-check-icon"
                    initial={prefersReducedMotion ? false : { scale: 0.4 }}
                    animate={{ scale: 1 }}
                    transition={{ type: 'spring', stiffness: 400, damping: 16 }}
                  >
                    <CheckCircle2 size={15} aria-hidden="true" />
                  </motion.span>
                )}
                <span>{item}</span>
              </motion.li>
            )
          })}
        </ul>

        <AnimatePresence initial={false}>
          {isReplyOpen ? (
            <motion.div
              key={`reply-${panel.id}`}
              className="gm-story-reply"
              initial={prefersReducedMotion ? false : { opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={prefersReducedMotion ? undefined : { opacity: 0, y: 4 }}
              transition={prefersReducedMotion ? { duration: 0 } : { duration: 0.2 }}
              aria-live="polite"
            >
              <span>{panel.trainerReply}</span>
              {onSelectStage ? (
                <button
                  type="button"
                  className="gm-story-jump-btn"
                  onClick={() => onSelectStage(panel.id)}
                >
                  Посмотреть в песочнице
                  <ArrowDownRight size={12} aria-hidden="true" />
                </button>
              ) : null}
            </motion.div>
          ) : null}
        </AnimatePresence>
      </motion.div>

      <button
        type="button"
        className="gm-story-prompt-pill"
        aria-expanded={isReplyOpen}
        onClick={() => { finish(); setReplyOpen(!isReplyOpen) }}
      >
        <Sparkles size={14} aria-hidden="true" />
        <span>{isReplyOpen ? 'Скрыть ответ' : step === 1 || step === 2 ? 'Показать результат' : panel.promptLabel}</span>
      </button>
    </motion.div>
  )
}
