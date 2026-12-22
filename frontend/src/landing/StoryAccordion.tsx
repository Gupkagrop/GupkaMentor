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
      'План шагов · 4 этапа',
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
  const [openedReplies, setOpenedReplies] = useState<Partial<Record<string, boolean>>>({})

  const handleTogglePrompt = (id: string) => {
    setOpenedReplies((prev) => ({ ...prev, [id]: !prev[id] }))
  }

  return (
    <div className="gm-story-row" role="region" aria-label="Три фазы работы в GupkaMentor">
      {STORY_PANELS.map((panel, index) => {
        const isActive = index === activeIndex
        const isReplyOpen = Boolean(openedReplies[panel.id])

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
              alt={panel.alt}
              width={panel.width}
              height={panel.height}
              loading="lazy"
              className="gm-story-bg"
            />
            <span className="gm-story-scrim" aria-hidden="true" />

            <button
              type="button"
              className="gm-story-head-btn"
              aria-expanded={isActive}
              onClick={() => setActiveIndex(index)}
            >
              <span className="gm-story-badge">{panel.badge}</span>
              <span className="gm-story-heading">{panel.heading}</span>
            </button>

            <AnimatePresence initial={false}>
              {isActive ? (
                <motion.div
                  key={`body-${panel.id}`}
                  className="gm-story-body"
                  initial={prefersReducedMotion ? false : { opacity: 0, y: 12 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={prefersReducedMotion ? undefined : { opacity: 0, y: 8 }}
                  transition={prefersReducedMotion ? { duration: 0 } : { duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
                >
                  <div className="gm-story-glass-card">
                    <div className="gm-story-card-title">
                      <span>Контрольный список этапа</span>
                      <span style={{ fontFamily: "var(--gm-font-mono, 'IBM Plex Mono', monospace)", fontSize: 11 }}>
                        {isReplyOpen ? '4 / 4' : '3 / 4'}
                      </span>
                    </div>
                    <ul className="gm-story-checklist">
                      {panel.checklist.map((item, itemIdx) => {
                        const isPendingLast = itemIdx === panel.checklist.length - 1 && !isReplyOpen
                        return (
                          <motion.li
                            key={item}
                            className={`gm-story-check-item${isPendingLast ? ' is-pending' : ''}`}
                            initial={prefersReducedMotion ? false : { opacity: 0, x: -6 }}
                            whileInView={{ opacity: 1, x: 0 }}
                            viewport={{ once: true, amount: 0.5 }}
                            transition={
                              prefersReducedMotion
                                ? { duration: 0 }
                                : { duration: 0.24, delay: 0.15 + itemIdx * 0.16, ease: [0.23, 1, 0.32, 1] }
                            }
                          >
                            {isPendingLast ? (
                              <Loader2 size={15} className="gm-story-spinner" aria-hidden="true" />
                            ) : (
                              <CheckCircle2 size={15} className="gm-story-check-icon" aria-hidden="true" />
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
                  </div>

                  <button
                    type="button"
                    className="gm-story-prompt-pill"
                    aria-expanded={isReplyOpen}
                    onClick={() => handleTogglePrompt(panel.id)}
                  >
                    <Sparkles size={14} aria-hidden="true" />
                    <span>{panel.promptLabel}</span>
                  </button>
                </motion.div>
              ) : null}
            </AnimatePresence>
          </motion.article>
        )
      })}
    </div>
  )
}
