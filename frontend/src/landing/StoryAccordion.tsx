import { type JSX, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import { ArrowDownRight, CheckCircle2, Sparkles } from 'lucide-react'
import storyParkImg from './assets/story-park.jpg'
import storyWorkshopImg from './assets/story-workshop.jpg'
import storySunsetImg from './assets/story-sunset.jpg'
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
    image: storyParkImg,
    width: 1152,
    height: 864,
    alt: 'Светлый парк для спокойного разбора гипотез и заметок интервью',
    checklist: [
      'Анализ интервью · 12 записей (пример)',
      'Поиск по FTS5 · M01–M04',
      'Маскировка контактов перед LLM',
      'Черновик ИКР · готов к правке',
    ],
    promptLabel: 'Собрать план интервью',
    trainerReply:
      'План из 7 открытых вопросов собран без наводящих формулировок. Распознанные email и телефоны маскируются перед отправкой модели.',
  },
  {
    id: 'smarter',
    badge: '2 Проектирование',
    heading: 'Определите, что войдёт в продукт',
    image: storyWorkshopImg,
    width: 864,
    height: 1152,
    alt: 'Светлая мастерская с арочными окнами, символизирующая проектирование продукта',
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
    image: storySunsetImg,
    width: 672,
    height: 756,
    alt: 'Тёплый закат над спокойным горизонтом для этапа запуска первого спринта',
    checklist: [
      'Оценка бэклога · 5 задач',
      'Ёмкость команды · 36 из 40 ч',
      'План шагов · 4 этапа',
      'Экспорт пакета · MD / JSON / ZIP',
    ],
    promptLabel: 'Сформировать Спринт 1',
    trainerReply:
      'Спринт 1 (22.12 — 05.01) готов: 36 ч распределены по задачам, 4 ч оставлены на ревью DoD и непредвиденные правки.',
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
          <article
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
              <h3 className="gm-story-heading">{panel.heading}</h3>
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
                        4 / 4
                      </span>
                    </div>
                    <ul className="gm-story-checklist">
                      {panel.checklist.map((item) => (
                        <li key={item} className="gm-story-check-item">
                          <CheckCircle2 size={15} className="gm-story-check-icon" aria-hidden="true" />
                          <span>{item}</span>
                        </li>
                      ))}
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
          </article>
        )
      })}
    </div>
  )
}
