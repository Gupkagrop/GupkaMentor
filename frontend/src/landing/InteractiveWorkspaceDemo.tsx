import { useSequence } from './useSequence'
import { type JSX, type KeyboardEvent, useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'motion/react'
import {
  ArrowUpRight,
  CalendarRange,
  Check,
  CheckCircle2,
  Compass,
  LayoutGrid,
  ListTodo,
  Map,
  RotateCcw,
  Sparkles,
  Target,
  Wrench,
} from 'lucide-react'
import './interactive.css'

export type StageId =
  | 'ikr'
  | 'research'
  | 'smarter'
  | 'lean-canvas'
  | 'story-map'
  | 'backlog'
  | 'sprint'

export type InteractiveWorkspaceDemoProps = {
  activeStageId?: StageId
  onActiveStageChange?: (stageId: StageId) => void
  ctaHref?: string
  ctaLabel?: string
  onNavigate?: (path: string) => void
}

type PromptOption = {
  id: string
  label: string
  reply: string
}

type StageMeta = {
  id: StageId
  label: string
  kicker: string
  title: string
  icon: typeof Target
  tools: string[]
  userPrompt: string
  agentMessage: string
  quickPrompts: PromptOption[]
  defaultApplied: boolean
  draftActionLabel?: string
}

const DEMO_STAGES: StageMeta[] = [
  {
    id: 'ikr',
    label: 'ИКР',
    kicker: 'Раздел 1 · Идеальный конечный результат',
    title: 'Формулировка ИКР',
    icon: Target,
    tools: ['search_materials', 'get_materials · M01'],
    userPrompt: 'Сформулируй ИКР для сервиса контроля подписок без лишних настроек.',
    agentMessage: 'Собрал результат вокруг забытых автосписаний и сверил ограничение по приватности с M01.',
    quickPrompts: [
      {
        id: 'ikr-check',
        label: 'Как проверить гипотезу?',
        reply: 'ИКР проверяем: доля нежелательных списаний за 60 дней легко считается по событиям отмены.',
      },
      {
        id: 'ikr-risk',
        label: 'Уточнить ограничение',
        reply: 'Добавлен запрет на хранение номеров карт и полных писем: парсинг идёт только по метаданным счетов.',
      },
    ],
    defaultApplied: true,
  },
  {
    id: 'research',
    label: 'Исследование',
    kicker: 'Раздел 2 · Интервью и гипотезы',
    title: 'План проверки гипотез',
    icon: Compass,
    tools: ['search_materials', 'get_materials · M01, M02'],
    userPrompt: 'Выдели главные гипотезы из первых заметок и пометь источники без ПДн.',
    agentMessage: 'В материалах M01 и M02 контакты уже заменены токенами. Оставил три проверяемые гипотезы.',
    quickPrompts: [
      {
        id: 'res-bias',
        label: 'Найти наводящие вопросы',
        reply: 'Заменил вопрос «Вам нужен трекер?» на «Когда в последний раз заметили лишнее списание?».',
      },
      {
        id: 'res-pii',
        label: 'Проверить маскировку',
        reply: 'В примере карточек распознанные телефоны и email заменяются метками перед отправкой модели.',
      },
    ],
    defaultApplied: true,
  },
  {
    id: 'smarter',
    label: 'SMARTER',
    kicker: 'Раздел 3 · Измеримая цель',
    title: 'Критерии SMARTER',
    icon: CheckCircle2,
    tools: ['get_materials · M02', 'get_artifact · ikr'],
    userPrompt: 'Переведи ИКР в семь критериев SMARTER на ближайший квартал.',
    agentMessage: 'Заполнил все семь пунктов и привязал срок к первому квартальному срезу.',
    quickPrompts: [
      {
        id: 'sm-metric',
        label: 'Усилить метрику',
        reply: 'Метрика уточнена: не просто «уведомления», а минимум 25% подписок, отменённых до продления.',
      },
      {
        id: 'sm-time',
        label: 'Сдвинуть срок',
        reply: 'При сокращении до 8 недель лучше оставить только импорт чеков из почты и список дат.',
      },
    ],
    defaultApplied: true,
  },
  {
    id: 'lean-canvas',
    label: 'Lean Canvas',
    kicker: 'Раздел 4 · Модель ценности',
    title: 'Ключевые блоки Lean Canvas',
    icon: LayoutGrid,
    tools: ['get_artifact · smarter', 'get_materials · M03'],
    userPrompt: 'Собери компактный Lean Canvas без общих формулировок.',
    agentMessage: 'Свёл проблему, решение, каналы и метрики к данным из M03 и критериев SMARTER.',
    quickPrompts: [
      {
        id: 'lc-channel',
        label: 'Уточнить канал',
        reply: 'Вместо широкой рекламы лучше протестировать партнёрскую статью и разбор выписок в Telegram-чатах.',
      },
      {
        id: 'lc-cost',
        label: 'Проверить экономику',
        reply: 'Для MVP достаточен один сервер SQLite и фоновый парсер уведомлений без тяжёлых очередей.',
      },
    ],
    defaultApplied: true,
  },
  {
    id: 'story-map',
    label: 'Story Map',
    kicker: 'Раздел 5 · Пользовательский поток',
    title: 'Карта историй и MVP',
    icon: Map,
    tools: ['get_artifact · lean-canvas', 'get_materials · M04'],
    userPrompt: 'Раздели путь пользователя на первую версию и второй релиз.',
    agentMessage: 'Срез MVP покрывает добавление подписок и напоминания за 3 дня. Аналитика вынесена в Релиз 2.',
    quickPrompts: [
      {
        id: 'map-cut',
        label: 'Сократить MVP',
        reply: 'Если убрать автопоиск по почте из MVP, запуск ускорится на 10 часов при ручном добавлении за минуту.',
      },
      {
        id: 'map-edge',
        label: 'Добавить крайний случай',
        reply: 'В поток «Управление» добавлена карточка годовых тарифов с напоминанием за 14 дней.',
      },
    ],
    defaultApplied: true,
  },
  {
    id: 'backlog',
    label: 'Бэклог',
    kicker: 'Раздел 6 · Задачи и оценки',
    title: 'Оценённый бэклог MVP',
    icon: ListTodo,
    tools: ['get_artifact · story-map'],
    userPrompt: 'Разбей MVP на конкретные задачи с часами и ролью исполнителя.',
    agentMessage: 'Подготовил 5 задач на 36 часов. Задачи на тексты и проверку правил помечены для агента.',
    quickPrompts: [
      {
        id: 'bl-split',
        label: 'Декомпозировать 12 ч',
        reply: 'Крупную задачу напоминаний можно разбить на шаблон письма (4 ч) и планировщик дат (8 ч).',
      },
      {
        id: 'bl-agent',
        label: 'Что делегировать агенту',
        reply: 'Агент безопасно закроет генерацию тест-кейсов и черновик справки, а код и API проверит человек.',
      },
    ],
    defaultApplied: true,
  },
  {
    id: 'sprint',
    label: 'Спринт',
    kicker: 'Раздел 7 · Готовый черновик',
    title: 'Спринт 1',
    icon: CalendarRange,
    tools: ['FTS5 · M01–M04', 'Бэклог · 40 ч'],
    userPrompt: 'Собери Спринт 1 на две недели с буфером 4 часа на ревью.',
    agentMessage: 'Взял задачи из бэклога и сверил их с интервью M01–M04. На работу уйдёт 36 часов из 40. Ещё 4 часа оставил на проверку.',
    quickPrompts: [
      {
        id: 'sp-buffer',
        label: 'Проверить буфер',
        reply: 'Резерв 4 ч (10% ёмкости) закрывает доработки после первых тестов уведомлений.',
      },
      {
        id: 'sp-dod',
        label: 'Уточнить DoD',
        reply: 'В DoD включены проверка мобильного экрана, отсутствие ПДн в логах и зелёный прогон тестов.',
      },
    ],
    defaultApplied: false,
    draftActionLabel: 'Применить черновик',
  },
]

const SMARTER_ROWS = [
  { letter: 'S', name: 'Конкретность', value: 'Веб-сервис учёта подписок с напоминанием до даты списания' },
  { letter: 'M', name: 'Измеримость', value: '25% отменённых ненужных продлений за 60 дней' },
  { letter: 'A', name: 'Достижимость', value: '1 разработчик, 1 дизайнер, стек FastAPI + React' },
  { letter: 'R', name: 'Уместность', value: '10 из 12 респондентов забывали про пробные периоды' },
  { letter: 'T', name: 'Срок', value: 'Публичный MVP через 12 недель от старта' },
  { letter: 'E', name: 'Оценка', value: 'Еженедельный срез активации и открываемости уведомлений' },
  { letter: 'R', name: 'Корректировка', value: 'Пересмотр правил напоминаний после первых 50 пользователей', wide: true },
]

const BACKLOG_ITEMS: Array<{ title: string; hours: string; owner: 'human' | 'agent' }> = [
  { title: 'Схема подписок и дат продления (SQLite)', hours: '6 ч', owner: 'human' },
  { title: 'Форма добавления и редактирования подписки', hours: '8 ч', owner: 'human' },
  { title: 'Планировщик уведомлений за 3 и 14 дней', hours: '10 ч', owner: 'human' },
  { title: 'Тексты писем и проверка формулировок без ПДн', hours: '6 ч', owner: 'agent' },
  { title: 'Тест-кейсы на високосные даты и часовые пояса', hours: '6 ч', owner: 'agent' },
]

const PREVIEW_DELAYS = [650, 1850, 1150, 2150, 1650, 1050] as const

function PreviewText({ text, typing }: { text: string; typing: boolean }) {
  const [length, setLength] = useState(0)
  useEffect(() => {
    if (!typing) return
    const timer = window.setInterval(() => {
      setLength(value => Math.min(text.length, value + 2))
    }, Math.max(25, 3500 / text.length))
    return () => window.clearInterval(timer)
  }, [text, typing])
  if (!typing) return <>{text}</>
  return (
    <span aria-label={text} role="group">
      <span aria-hidden="true">{text.slice(0, length)}</span>
      <span aria-hidden="true" style={{ visibility: 'hidden' }}>{text.slice(length)}</span>
    </span>
  )
}

function renderArtifactBody(stageId: StageId, isApplied: boolean, phase: number): JSX.Element {
  switch (stageId) {
    case 'ikr':
      return (
        <>
          <div className="gm-demo-card-block">
            <p className="gm-demo-block-label">Идеальный результат</p>
            <p className="gm-demo-block-text">
              Пользователь видит дату каждого списания и успевает отменить ненужную подписку одним переходом без ручных таблиц.
            </p>
          </div>
          <div className="gm-demo-two-col">
            <div className="gm-demo-card-block">
              <p className="gm-demo-block-label">Ограничение</p>
              <p className="gm-demo-block-text">
                Не хранить реквизиты карт и полные тексты писем — только сумму, периодичность и название сервиса.
              </p>
            </div>
            <div className="gm-demo-card-block">
              <p className="gm-demo-block-label">Критерий проверки</p>
              <p className="gm-demo-block-text">
                Не менее 25% подписок с флагом «не пользуюсь» отменены до очередного списания.
              </p>
            </div>
          </div>
          <div className="gm-demo-tag-row">
            <span className="gm-demo-tag">Источник: M01</span>
            <span className="gm-demo-tag">Маскировка ПДн</span>
            <span className="gm-demo-tag">Обновлено агентом</span>
          </div>
        </>
      )
    case 'research':
      return (
        <>
          <ul className="gm-demo-list">
            <li className="gm-demo-list-row">
              <span><strong>H1:</strong> 70% пользователей забывают дату окончания пробного периода.</span>
              <span className="gm-demo-tag">M01</span>
            </li>
            <li className="gm-demo-list-row">
              <span><strong>H2:</strong> Напоминание за 3 дня воспринимается спокойнее, чем в день списания.</span>
              <span className="gm-demo-tag">M02</span>
            </li>
            <li className="gm-demo-list-row">
              <span><strong>H3:</strong> Годовые подписки чаще теряются из виду, чем помесячные.</span>
              <span className="gm-demo-tag">M02</span>
            </li>
          </ul>
          <div className="gm-demo-two-col">
            <div className="gm-demo-card-block">
              <p className="gm-demo-block-label">План интервью</p>
              <p className="gm-demo-block-text">12 респондентов · 7 открытых вопросов</p>
            </div>
            <div className="gm-demo-card-block">
              <p className="gm-demo-block-label">Безопасность</p>
              <p className="gm-demo-block-text">Маскировка email и телефонов перед LLM</p>
            </div>
          </div>
        </>
      )
    case 'smarter':
      return (
        <div className="gm-demo-smarter-grid">
          {SMARTER_ROWS.map((row) => (
            <div
              key={`${row.letter}-${row.name}`}
              className={`gm-demo-smarter-item${row.wide ? ' gm-demo-smarter-item-wide' : ''}`}
            >
              <span className="gm-demo-smarter-letter">{row.letter}</span>
              <div className="gm-demo-smarter-copy">
                <span className="gm-demo-smarter-name">{row.name}</span>
                <span className="gm-demo-smarter-val">{row.value}</span>
              </div>
            </div>
          ))}
        </div>
      )
    case 'lean-canvas':
      return (
        <div className="gm-demo-two-col">
          <div className="gm-demo-card-block">
            <p className="gm-demo-block-label">Проблема</p>
            <p className="gm-demo-block-text">
              Люди забывают про автопродления и узнают о списании только из пуш-уведомления банка.
            </p>
          </div>
          <div className="gm-demo-card-block">
            <p className="gm-demo-block-label">Ценностное предложение</p>
            <p className="gm-demo-block-text">
              Один тихий календарь всех подписок с точным напоминанием за 3 и 14 дней.
            </p>
          </div>
          <div className="gm-demo-card-block">
            <p className="gm-demo-block-label">Решение (MVP)</p>
            <p className="gm-demo-block-text">
              Быстрое добавление сервиса, расчёт ближайшей даты и чек-лист отмены без доступа к банку.
            </p>
          </div>
          <div className="gm-demo-card-block">
            <p className="gm-demo-block-label">Каналы и метрики</p>
            <p className="gm-demo-block-text">
              Статьи о личном бюджете и Telegram-сообщества. Метрика: доля вовремя отменённых подписок.
            </p>
          </div>
        </div>
      )
    case 'story-map':
      return (
        <div className="gm-demo-story-lanes">
          <div className="gm-demo-story-lane">
            <div className="gm-demo-lane-head">Добавление</div>
            <div className="gm-demo-lane-card">
              <span>Ручной ввод сервиса и даты</span>
              <span className="gm-demo-slice-badge">MVP</span>
            </div>
            <div className="gm-demo-lane-card">
              <span>Импорт чеков из почты</span>
              <span className="gm-demo-slice-badge" data-release="r2">Релиз 2</span>
            </div>
          </div>
          <div className="gm-demo-story-lane">
            <div className="gm-demo-lane-head">Контроль</div>
            <div className="gm-demo-lane-card">
              <span>Календарь на 30 дней</span>
              <span className="gm-demo-slice-badge">MVP</span>
            </div>
            <div className="gm-demo-lane-card">
              <span>Сводка годовых трат</span>
              <span className="gm-demo-slice-badge" data-release="r2">Релиз 2</span>
            </div>
          </div>
          <div className="gm-demo-story-lane">
            <div className="gm-demo-lane-head">Отмена</div>
            <div className="gm-demo-lane-card">
              <span>Напоминание за 3 и 14 дней</span>
              <span className="gm-demo-slice-badge">MVP</span>
            </div>
            <div className="gm-demo-lane-card">
              <span>Ссылки на страницы отмены</span>
              <span className="gm-demo-slice-badge" data-release="r2">Релиз 2</span>
            </div>
          </div>
        </div>
      )
    case 'backlog':
      return (
        <>
          <ul className="gm-demo-list">
            {BACKLOG_ITEMS.map((item) => (
              <li key={item.title} className="gm-demo-list-row">
                <span>{item.title}</span>
                <span className="gm-demo-task-meta">
                  <span className="gm-demo-hours">{item.hours}</span>
                  <span className="gm-demo-owner-badge" data-owner={item.owner}>
                    {item.owner}
                  </span>
                </span>
              </li>
            ))}
          </ul>
          <div className="gm-demo-tag-row">
            <span className="gm-demo-tag">Итого: 36 ч</span>
            <span className="gm-demo-tag">human: 24 ч</span>
            <span className="gm-demo-tag">agent: 12 ч</span>
          </div>
        </>
      )
    case 'sprint':
      return (
        <>
          <div className="gm-demo-card-block">
            <div className="gm-demo-capacity-head">
              <span className="gm-demo-block-label" style={{ marginBottom: 0 }}>
                Ёмкость · 22.12 — 05.01
              </span>
              <span className="gm-demo-capacity-num">{phase < 5 ? 0 : 36} / 40 ч</span>
            </div>
            <div className="gm-demo-capacity-bar" role="progressbar" aria-valuenow={phase < 5 ? 0 : 36} aria-valuemin={0} aria-valuemax={40} aria-label="Заполненность спринта">
              <motion.div
                className="gm-demo-capacity-fill"
                initial={{ scaleX: 0 }}
                animate={{ scaleX: phase < 5 ? 0 : 0.9 }}
                transition={{ duration: 0.6, ease: [0.23, 1, 0.32, 1] }}
              />
            </div>
          </div>
          <ul className="gm-demo-list">
            <li className="gm-demo-list-row">
              <span><strong>1.</strong> Модель хранения и миграция подписок</span>
              <span className="gm-demo-hours">6 ч</span>
            </li>
            <li className="gm-demo-list-row">
              <span><strong>2.</strong> Экран списка и форма быстрого добавления</span>
              <span className="gm-demo-hours">8 ч</span>
            </li>
            <li className="gm-demo-list-row">
              <span><strong>3.</strong> Планировщик напоминаний и шаблоны без ПДн</span>
              <span className="gm-demo-hours">16 ч</span>
            </li>
            <li className="gm-demo-list-row">
              <span><strong>4.</strong> Тест-кейсы дат, DoD и буфер на ревью</span>
              <span className="gm-demo-hours">6 + 4 ч</span>
            </li>
          </ul>
          <div className="gm-demo-tag-row">
            <span className="gm-demo-tag">DoD: тесты зелёные</span>
            <span className="gm-demo-tag">Пример спринта</span>
            <span className="gm-demo-tag">{isApplied ? 'Статус: Активный' : 'Ждёт подтверждения'}</span>
          </div>
        </>
      )
  }
}

export function InteractiveWorkspaceDemo({
  activeStageId: controlledStageId,
  onActiveStageChange,
  ctaHref = '/register',
  ctaLabel = 'Начать свой проект',
  onNavigate,
}: InteractiveWorkspaceDemoProps): JSX.Element {
  const prefersReducedMotion = useReducedMotion()
  const [internalActiveId, setInternalActiveId] = useState<StageId>('sprint')
  const activeId = controlledStageId ?? internalActiveId
  const setActiveId = (nextId: StageId) => {
    if (controlledStageId === undefined) setInternalActiveId(nextId)
    onActiveStageChange?.(nextId)
  }
  const [appliedMap, setAppliedMap] = useState<Record<StageId, boolean>>(() => {
    const initial = {} as Record<StageId, boolean>
    for (const stage of DEMO_STAGES) {
      initial[stage.id] = stage.defaultApplied
    }
    return initial
  })
  const [selectedPromptByStage, setSelectedPromptByStage] = useState<Partial<Record<StageId, string>>>({})
  const [isNarrow, setIsNarrow] = useState(false)
  const [isThinking, setIsThinking] = useState(false)
  const preview = useSequence(PREVIEW_DELAYS)
  const phase = activeId === 'sprint' ? preview.step : PREVIEW_DELAYS.length
  const thinkingTimerRef = useRef<number | null>(null)

  const triggerThinking = () => {
    if (prefersReducedMotion || typeof window === 'undefined') return
    if (thinkingTimerRef.current !== null) window.clearTimeout(thinkingTimerRef.current)
    setIsThinking(true)
    thinkingTimerRef.current = window.setTimeout(() => {
      thinkingTimerRef.current = null
      setIsThinking(false)
    }, 320)
  }

  useEffect(() => {
    return () => {
      if (thinkingTimerRef.current !== null && typeof window !== 'undefined') {
        window.clearTimeout(thinkingTimerRef.current)
      }
    }
  }, [])

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return
    const mq = window.matchMedia('(max-width: 899px)')
    const sync = () => setIsNarrow(mq.matches)
    sync()
    mq.addEventListener('change', sync)
    return () => mq.removeEventListener('change', sync)
  }, [])

  useEffect(() => {
    if (!isNarrow || typeof document === 'undefined') return
    const tab = document.getElementById(`gm-demo-tab-${activeId}`)
    const dock = tab?.parentElement
    if (!tab || !dock) return
    // Центрируем вкладку, не прокручивая страницу мимо обложки.
    dock.scrollLeft += tab.getBoundingClientRect().left - dock.getBoundingClientRect().left
      + (tab.offsetWidth - dock.clientWidth) / 2
  }, [activeId, isNarrow])

  const activeStage = DEMO_STAGES.find((stage) => stage.id === activeId) ?? DEMO_STAGES[0]
  const appliedCount = DEMO_STAGES.filter((stage) => appliedMap[stage.id]).length
  const totalCount = DEMO_STAGES.length
  const isComplete = appliedCount === totalCount
  const isCurrentApplied = appliedMap[activeStage.id]
  const selectedPromptId = selectedPromptByStage[activeStage.id]
  const activeReply = activeStage.quickPrompts.find((p) => p.id === selectedPromptId)?.reply

  const handleApplyDraft = (stageId: StageId) => {
    setAppliedMap((prev) => ({ ...prev, [stageId]: true }))
  }

  const handleResetDemo = () => {
    const initial = {} as Record<StageId, boolean>
    for (const stage of DEMO_STAGES) {
      initial[stage.id] = stage.defaultApplied
    }
    setAppliedMap(initial)
    setSelectedPromptByStage({})
    setActiveId('sprint')
  }

  const handleTabKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    let nextIndex = -1
    if (event.key === 'ArrowDown' || event.key === 'ArrowRight') {
      nextIndex = (index + 1) % DEMO_STAGES.length
    } else if (event.key === 'ArrowUp' || event.key === 'ArrowLeft') {
      nextIndex = (index - 1 + DEMO_STAGES.length) % DEMO_STAGES.length
    } else if (event.key === 'Home') {
      nextIndex = 0
    } else if (event.key === 'End') {
      nextIndex = DEMO_STAGES.length - 1
    }
    if (nextIndex === -1) return
    event.preventDefault()
    const nextStage = DEMO_STAGES[nextIndex]
    setActiveId(nextStage.id)
    if (typeof document !== 'undefined') {
      document.getElementById(`gm-demo-tab-${nextStage.id}`)?.focus()
    }
  }

  const transition = prefersReducedMotion ? { duration: 0 } : { duration: 0.22, ease: [0.22, 1, 0.36, 1] as const }

  return (
    <div
      className="gm-demo-shell"
      ref={preview.ref}
      data-phase={phase}
      onPointerDownCapture={event => {
        if (!(event.target as Element).closest('.gm-preview-skip')) preview.finish()
      }}
      onFocusCapture={event => {
        if (!event.target.closest('.gm-preview-skip')) preview.finish()
      }}
    >
      <div className="gm-demo-window">
        <div className="gm-demo-topbar">
          <div className="gm-demo-topbar-left">
            <span className="gm-demo-dots" aria-hidden="true">
              <span className="gm-demo-dot" />
              <span className="gm-demo-dot" />
              <span className="gm-demo-dot" />
            </span>
            <span className="gm-demo-title">Пример проекта · Сканер подписок</span>
          </div>

          <div className="gm-demo-topbar-right">
            {phase < PREVIEW_DELAYS.length && (
              <button type="button" className="gm-demo-reset-btn gm-preview-skip" onClick={preview.finish}>
                Пропустить показ
              </button>
            )}
            <motion.span
              key={appliedCount}
              className="gm-demo-progress"
              data-complete={isComplete ? 'true' : 'false'}
              initial={prefersReducedMotion ? false : { scale: 0.92 }}
              animate={{ scale: 1 }}
              transition={prefersReducedMotion ? { duration: 0 } : { type: 'spring', stiffness: 420, damping: 22 }}
              aria-live="polite"
            >
              {isComplete ? <Check size={13} aria-hidden="true" /> : null}
              <span>{`${appliedCount} из ${totalCount}`}</span>
            </motion.span>
            {isComplete ? (
              <button type="button" className="gm-demo-reset-btn" onClick={handleResetDemo}>
                <RotateCcw size={11} style={{ marginRight: 4, verticalAlign: '-1px' }} aria-hidden="true" />
                Сбросить
              </button>
            ) : null}
          </div>
        </div>

        <div className="gm-demo-grid">
          {/* В DOM сначала вкладки — на мобильном визуальный порядок совпадает с Tab */}
          <div
            className="gm-demo-dock"
            role="tablist"
            aria-label="Этапы PDLC"
            aria-orientation={isNarrow ? 'horizontal' : 'vertical'}
          >
            {DEMO_STAGES.map((stage, index) => {
              const Icon = stage.icon
              const isSelected = stage.id === activeId
              const isApplied = appliedMap[stage.id]
              return (
                <button
                  key={stage.id}
                  id={`gm-demo-tab-${stage.id}`}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  aria-controls="gm-demo-tabpanel"
                  tabIndex={isSelected ? 0 : -1}
                  className="gm-demo-tab"
                  onClick={() => {
                    if (stage.id !== activeId) triggerThinking()
                    setActiveId(stage.id)
                  }}
                  onKeyDown={(event) => handleTabKeyDown(event, index)}
                >
                  {isSelected ? (
                    <motion.span
                      layoutId="gm-demo-active-tab"
                      className="gm-demo-tab-indicator"
                      transition={
                        prefersReducedMotion
                          ? { duration: 0 }
                          : { type: 'spring', stiffness: 460, damping: 34 }
                      }
                    />
                  ) : null}
                  <span className="gm-demo-tab-content">
                    <Icon size={14} aria-hidden="true" />
                    <span className="gm-demo-tab-label">{stage.label}</span>
                  </span>
                  <span
                    className="gm-demo-status-dot"
                    data-status={isApplied ? 'applied' : 'draft'}
                    title={isApplied ? 'Применено' : 'Черновик готов'}
                    aria-hidden="true"
                  />
                </button>
              )
            })}
          </div>

          {/* Левая зона (на десктопе слева через grid-template-areas): диалог с ИИ-тренером */}
          <div className="gm-demo-chat">
            <div>
              <div className="gm-demo-chat-head">
                <span className="gm-demo-agent-label">
                  <span className="gm-demo-agent-icon" aria-hidden="true">
                    <Sparkles size={13} />
                  </span>
                  ИИ-наставник
                </span>
                <span className="gm-demo-mode-pill">Авто</span>
              </div>

              <div className="gm-demo-tools" aria-label="Использованные инструменты чтения">
                {activeStage.tools.map((tool, toolIdx) => (
                  <motion.span
                    key={`${activeStage.id}-${tool}`}
                    className="gm-demo-tool-pill"
                    initial={prefersReducedMotion ? false : { opacity: 0, y: 4 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={
                      prefersReducedMotion
                        ? { duration: 0 }
                        : { duration: 0.24, delay: toolIdx * 0.06, ease: [0.23, 1, 0.32, 1] }
                    }
                  >
                    <Wrench size={10} aria-hidden="true" />
                    {tool}
                  </motion.span>
                ))}
              </div>

              <div className="gm-demo-bubbles">
                <div className="gm-demo-bubble gm-demo-bubble-user">
                  <PreviewText key={activeId} text={activeStage.userPrompt} typing={phase === 1} />
                </div>
                {isThinking || phase === 2 ? (
                  <div className="gm-demo-bubble gm-demo-bubble-thinking" role="status" aria-live="polite">
                    <span className="gm-thinking-dots" aria-hidden="true">
                      <span className="gm-thinking-dot" />
                      <span className="gm-thinking-dot" />
                      <span className="gm-thinking-dot" />
                    </span>
                    <span>{phase === 2 ? 'Ищу источники в SQLite FTS5…' : 'Наставник сверяет материалы…'}</span>
                  </div>
                ) : (
                  <motion.div
                    key={`agent-${activeStage.id}`}
                    className="gm-demo-bubble gm-demo-bubble-agent"
                    initial={prefersReducedMotion ? false : { opacity: 0, y: 5 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={prefersReducedMotion ? { duration: 0 } : { duration: 0.22 }}
                  >
                    <PreviewText text={activeStage.agentMessage} typing={phase === 3} />
                  </motion.div>
                )}
                <AnimatePresence mode="wait">
                  {activeReply ? (
                    <motion.div
                      key={`${activeStage.id}-${selectedPromptId}`}
                      className="gm-demo-bubble gm-demo-bubble-reply"
                      initial={prefersReducedMotion ? false : { opacity: 0, y: 6 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={prefersReducedMotion ? undefined : { opacity: 0, y: -4 }}
                      transition={transition}
                      aria-live="polite"
                    >
                      {activeReply}
                    </motion.div>
                  ) : null}
                </AnimatePresence>
              </div>
            </div>

            <div className="gm-demo-chat-footer">
              <div>
                <p className="gm-demo-prompts-label">Быстрый вопрос по этапу</p>
                <div className="gm-demo-prompts">
                  {activeStage.quickPrompts.map((prompt) => {
                    const selected = selectedPromptId === prompt.id
                    return (
                      <button
                        key={prompt.id}
                        type="button"
                        className="gm-demo-prompt-btn"
                        aria-pressed={selected}
                        onClick={() =>
                          setSelectedPromptByStage((prev) => ({
                            ...prev,
                            [activeStage.id]: selected ? undefined : prompt.id,
                          }))
                        }
                      >
                        <span>{prompt.label}</span>
                        <ArrowUpRight size={13} aria-hidden="true" style={{ opacity: 0.6, flexShrink: 0 }} />
                      </button>
                    )
                  })}
                </div>
              </div>

              {isCurrentApplied ? (
                <div className="gm-demo-applied-badge">
                  <CheckCircle2 size={15} aria-hidden="true" />
                  Применено в проект
                </div>
              ) : (
                <button
                  type="button"
                  className="gm-demo-apply-btn"
                  onClick={() => handleApplyDraft(activeStage.id)}
                >
                  <Check size={15} aria-hidden="true" />
                  {activeStage.draftActionLabel ?? 'Применить черновик'}
                </button>
              )}

              <a
                href={ctaHref}
                className="gm-demo-cta-link"
                onClick={(event) => {
                  if (!onNavigate) return
                  event.preventDefault()
                  onNavigate(ctaHref)
                }}
              >
                {ctaLabel}
                <ArrowUpRight size={13} aria-hidden="true" />
              </a>
            </div>
          </div>

          {/* Правая зона: карточка артефакта */}
          <div
            id="gm-demo-tabpanel"
            role="tabpanel"
            aria-labelledby={`gm-demo-tab-${activeStage.id}`}
            className="gm-demo-artifact"
          >
            <AnimatePresence mode="wait">
              <motion.div
                key={activeStage.id}
                className="gm-demo-artifact-inner"
                initial={prefersReducedMotion ? false : { opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={prefersReducedMotion ? undefined : { opacity: 0, y: -6 }}
                transition={transition}
              >
                <div className="gm-demo-artifact-head">
                  <div>
                    <p className="gm-demo-artifact-kicker">{activeStage.kicker}</p>
                    <h3 className="gm-demo-artifact-title">{activeStage.title}</h3>
                  </div>
                  <motion.span
                    key={`${activeStage.id}-${isCurrentApplied ? 'a' : 'd'}`}
                    className="gm-demo-stage-badge"
                    data-status={isCurrentApplied ? 'applied' : 'draft'}
                    initial={prefersReducedMotion ? false : { scale: 0.92, opacity: 0.85 }}
                    animate={{ scale: 1, opacity: 1 }}
                    transition={prefersReducedMotion ? { duration: 0 } : { type: 'spring', stiffness: 420, damping: 24 }}
                  >
                    {isCurrentApplied
                      ? activeStage.id === 'sprint'
                        ? 'Применено · Активный'
                        : 'Применено'
                      : 'Черновик ожидает подтверждения'}
                  </motion.span>
                </div>

                {renderArtifactBody(activeStage.id, isCurrentApplied, phase)}
              </motion.div>
            </AnimatePresence>
          </div>
        </div>
      </div>
    </div>
  )
}
