import { BACKLOG_ITEMS, plannedHours } from './sampleSprint'
import { useState, type ReactNode } from 'react'
import { motion, useReducedMotion } from 'motion/react'
import { ArrowRight, Check, Quote, Search } from 'lucide-react'
import { useSequence } from './useSequence'

type ExampleProps = {
  title: string
  detail: string
  scene: string
  children: ReactNode
}

function Example({ title, detail, scene, children }: ExampleProps) {
  const reduced = useReducedMotion()
  const [near, setNear] = useState(false)
  return (
    <motion.article
      className="gm-bento-card"
      initial={reduced ? false : { opacity: 0, y: 22 }}
      whileInView={{ opacity: 1, y: 0 }}
      onViewportEnter={() => setNear(true)}
      viewport={{ once: true, amount: 0.01, margin: '160px' }}
      transition={{ duration: reduced ? 0 : 0.52, ease: [0.23, 1, 0.32, 1] }}
    >
      <h3 className="gm-bento-title">{title} <span className="gm-bento-title-muted">{detail}</span></h3>
      <div className={`gm-bento-stage gm-example gm-example-${scene}${near?' is-near':''}`}>
        <div className="gm-bento-preview">{children}</div>
      </div>
    </motion.article>
  )
}

const sources = [
  ['M01', 'Я замечаю подписку, когда уже пришло списание.'],
  ['M04', 'Хочу узнать о продлении хотя бы за день.'],
]

function Sources() {
  const [source, setSource] = useState(0)
  return (
    <Example title="Проверяйте выводы." detail="Прямо по цитатам." scene="sources">
      <div className="gm-example-label"><Search size={16} /> Продление подписки</div>
      <blockquote aria-live="polite">
        <Quote size={18} aria-hidden="true" />
        <span key={source}>{sources[source][1]}</span>
      </blockquote>
      <div className="gm-bento-chips">
        {sources.map(([id], index) => (
          <button type="button" className="gm-bento-chip" aria-pressed={index === source}
            key={id} onClick={() => setSource(index)}>Интервью {id}</button>
        ))}
      </div>
    </Example>
  )
}

const stories = [
  ['Добавить', 'Название и цена', 'Импорт из банка'],
  ['Отследить', 'Дата списания', 'Общий календарь'],
  ['Напомнить', 'За день до оплаты', 'Выбор канала'],
]

function Stories() {
  const [expanded, setExpanded] = useState(false)
  return (
    <Example title="Карта историй." detail="Что войдёт в первый выпуск?" scene="stories">
      <div className="gm-example-label">Путь пользователя <ArrowRight size={16} /></div>
      <div className="gm-example-map">
        {stories.map(([name, first, next]) => (
          <div key={name}>
            <strong>{name}</strong>
            <span>{first}</span>
            <span className="gm-example-next" data-expanded={expanded}>{expanded ? next : 'Позже'}</span>
          </div>
        ))}
      </div>
      <button type="button" className="gm-example-action" aria-pressed={expanded}
        onClick={() => setExpanded(!expanded)}>
        {expanded ? 'Оставить только первую версию' : 'Включить следующий выпуск'}
      </button>
    </Example>
  )
}

function Capacity() {
  const [hours, setHours] = useState(40)
  const reduced = useReducedMotion()
  const spare = hours - plannedHours
  return (
    <Example title="Планируйте спринт." detail="С запасом на проверку." scene="capacity">
      <div className="gm-example-label">Пять задач · {plannedHours} часов</div>
      <div className="gm-work-chart" data-over={spare < 0}>
        <motion.div className="gm-limit" aria-hidden="true"
          animate={{ y: -hours * 2 }} transition={{ duration: reduced ? 0 : 0.16 }} />
        {BACKLOG_ITEMS.map((item, index) => {
          const total = BACKLOG_ITEMS.slice(0, index + 1).reduce((sum, task) => sum + task.hours, 0)
          return (
            <div className="gm-work-column" key={item.title} title={item.title}>
              <span>{total} ч</span>
              <motion.div
                className="gm-work-bar"
                style={{ height: total * 2 }}
                initial={reduced ? false : { scaleY: 0 }}
                whileInView={{ scaleY: 1 }}
                viewport={{ once: true }}
                transition={{ duration: reduced ? 0 : 0.42, delay: reduced ? 0 : index * 0.07 }}
              />
              <span>+{item.hours} ч</span>
            </div>
          )
        })}
      </div>
      <label>Лимит спринта · {hours} ч
        <input type="range" min="28" max="56" step="2" value={hours}
          onChange={event => setHours(event.currentTarget.valueAsNumber)} />
      </label>
      <output className="gm-reserve" data-over={spare < 0}>{spare < 0 ? `Не хватает ${-spare} ч` : `Резерв команды · ${spare} ч`}</output>
    </Example>
  )
}

const STREAM_DELAYS = [500, 550, 550] as const
const chunks = ['Напомнить о платеже', ' за 24 часа', ' до продления подписки.']

function Draft() {
  const [approved, setApproved] = useState(false)
  const { ref, step } = useSequence(STREAM_DELAYS)
  return (
    <Example title="Наставник предлагает." detail="Вы решаете." scene="draft">
      <div ref={ref} className="gm-example-label">
        {approved ? <Check size={16} /> : null}
        {approved ? 'В бэклоге примера' : 'Черновик задачи · SSE'}
      </div>
      <p className="gm-example-stream" data-typing={step < chunks.length}>{chunks.slice(0, step).join('')}</p>
      <button type="button" className="gm-example-action" disabled={step < chunks.length}
        onClick={() => setApproved(!approved)}>
        {approved ? 'Вернуть в черновики' : 'Применить в примере'}
      </button>
    </Example>
  )
}

export function ProductExamples() {
  return (
    <>
      <div className="gm-bento-grid gm-bento-reverse"><Sources /><Stories /></div>
      <div className="gm-bento-grid"><Capacity /><Draft /></div>
    </>
  )
}
