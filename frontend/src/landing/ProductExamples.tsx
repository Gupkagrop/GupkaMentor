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
  return (
    <article className="gm-bento-card">
      <h3 className="gm-bento-title">{title} <span className="gm-bento-title-muted">{detail}</span></h3>
      <div className={`gm-bento-stage gm-example gm-example-${scene}`}>
        <div className="gm-bento-preview">{children}</div>
      </div>
    </article>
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
      <blockquote aria-live="polite"><Quote size={18} /> {sources[source][1]}</blockquote>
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
            <span className={expanded ? '' : 'gm-example-later'}>{next}</span>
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
  const spare = hours - 36
  return (
    <Example title="Планируйте спринт." detail="С запасом на проверку." scene="capacity">
      <div className="gm-example-label">Пять задач · 36 часов</div>
      <div className="gm-example-bars" aria-hidden="true">
        {[6, 8, 10, 6, 6].map((value, index) => (
          <motion.span key={index} title={`Задача ${index + 1} · ${value} ч`} animate={{ scaleY: value * 3 / hours }}
            transition={{ duration: reduced ? 0 : 0.4 }} />
        ))}
      </div>
      <label>Доступно {hours} ч
        <input type="range" min="28" max="56" step="2" value={hours}
          onChange={event => setHours(event.currentTarget.valueAsNumber)} />
      </label>
      <output>{spare < 0 ? `Не хватает ${-spare} ч` : `Резерв команды · ${spare} ч`}</output>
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
      <p className="gm-example-stream">{chunks.slice(0, step).join('')}</p>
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
