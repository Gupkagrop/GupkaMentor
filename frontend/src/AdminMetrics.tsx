import { useEffect, useState, type FormEvent } from 'react'
import { apiRequest, errorMessage } from './api/client'
import { Field, PrimaryButton } from './ui'

type Day = {
  day: string
  attempts: number
  new_requests: number
  retries: number
  model_requests: number
  errors: number
  prompt_tokens: number | null
  completion_tokens: number | null
  measured_attempts: number
  avg_response_ms: number | null
}

export type StorageHealth = {
  history?: [number,number,number,number][]
  service_memory_bytes?:number|null
  service_peak_bytes?:number|null
  service_max_bytes?:number|null
  memory_available_bytes?:number|null
  load_1m?:number|null
  state: 'ok' | 'stale' | 'missing' | 'unknown' | 'disabled'
  free_bytes: number | null
  verified_at?: string | null
  backup_bytes?: number | null
}

type ModelEvent = {at:string; failed:boolean; fallback:boolean; duration_ms:number}

type Metrics = {
  storage?: StorageHealth
  providers?: Array<{
    provider: string
    model: string
    last_event?: ModelEvent
    incidents?: ModelEvent[]
    attempts: number
    errors: number
    repairs: number
    p95_ms: number
    first_text_p95_ms: number | null
    queue_p95_ms: number
    fallback_attempts: number
  }>
  timezone: string
  build_sha?: string
  llm_model?: string
  retained_projects_created: number
  retained_projects_total: number
  days: Day[]
  errors_by_code: Record<string, number>
}

const number = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 })

export type TokenCellFormat = {
  primary: string
  secondary: string
  state: 'empty' | 'unmeasured' | 'measured'
}

export function formatTokenUsageCell(
  promptTokens: number | null,
  completionTokens: number | null,
  measuredCount: number,
  totalCount: number,
): TokenCellFormat {
  if (measuredCount > 0 && promptTokens !== null && completionTokens !== null) {
    return {
      primary: `${number.format(promptTokens)} / ${number.format(completionTokens)}`,
      secondary: `Измерено ${measuredCount} из ${totalCount}`,
      state: 'measured',
    }
  }
  if (totalCount === 0) {
    return {
      primary: '—',
      secondary: 'Запросов не было',
      state: 'empty',
    }
  }
  return {
    primary: 'Нет замера (до учёта токенов)',
    secondary: `Измерено ${measuredCount} из ${totalCount}`,
    state: 'unmeasured',
  }
}

export function StorageSummary({ storage }: { storage: StorageHealth }) {
  const labels = {
    ok: 'Копия проверена', stale: 'Копия старше 27 часов', missing: 'Нет подтверждённой копии',
    unknown: 'Не удалось прочитать статус', disabled: 'Мониторинг не настроен',
  }
  const low = storage.free_bytes != null && storage.free_bytes < 1024 ** 3
  return <section className="admin-storage" aria-label="Хранилище">
    <div>
      {storage.memory_available_bytes!=null && <span>Доступно {Math.round(storage.memory_available_bytes/1048576)} МиБ RAM · нагрузка за минуту {storage.load_1m??'—'}</span>}
      {storage.service_memory_bytes!=null&&<span>GupkaMentor · {Math.round(storage.service_memory_bytes/1048576)} МиБ
        {storage.service_peak_bytes!=null&&' · пик '+Math.round(storage.service_peak_bytes/1048576)+' МиБ'}
        {storage.service_max_bytes!=null&&' · предел '+Math.round(storage.service_max_bytes/1048576)+' МиБ'}</span>}
      {storage.memory_available_bytes!=null&&storage.memory_available_bytes<192*1048576&&<span role="alert">Мало памяти для соседних сайтов и обновлений</span>}
      {!low&&storage.free_bytes!=null&&storage.free_bytes<3*1024**3&&<span role="alert">Перед выпуском проверьте место для сборки и отката</span>}
      <span>Диск базы данных</span>
      <strong>{storage.free_bytes == null ? 'Нет данных' : number.format(storage.free_bytes / 1024 ** 3) + ' ГиБ свободно'}</strong>
      {low && <span role="alert">Осталось меньше 1 ГиБ</span>}
    </div>
    <div>
      <span>Резервная копия SQLite</span>
      <strong>{labels[storage.state]}</strong>
      {storage.verified_at && <span>{new Date(storage.verified_at).toLocaleString('ru-RU')}
        {storage.backup_bytes != null && ' · ' + number.format(storage.backup_bytes / 1024 ** 2) + ' МиБ'}</span>}
    </div>
  </section>
}

export function AdminMetricsContent({ metrics }: { metrics: Metrics }) {
  return <>
    <p className="admin-note">
      Сборка: <code>{metrics.build_sha ?? '—'}</code> · Модель ИИ: <code>{metrics.llm_model ?? '—'}</code>.
    </p>
    {metrics.storage && <StorageSummary storage={metrics.storage} />}
    {!!metrics.providers?.length && <section>
      <h3>Скорость моделей</h3>
      {metrics.providers.map(row=>row.last_event && <details key={row.provider+row.model}>
        <summary>{row.provider} · {row.model} · {row.last_event.failed?'последняя попытка с ошибкой':'последняя попытка успешна'} · {new Date(row.last_event.at).toLocaleString('ru-RU')}</summary>
        <p>Последние ошибки и переключения на резерв за время работы процесса</p>
        {!row.incidents?.length && <p>Нет событий в окне наблюдения.</p>}
        <ol>{row.incidents?.map((e,i)=><li key={e.at+i}>{new Date(e.at).toLocaleString('ru-RU')} · {e.fallback?'Резерв · ':''}{e.failed?'Ошибка':'Успешно'} · {e.duration_ms} мс</li>)}</ol>
      </details>)}
      <p className="admin-note">До 200 последних вызовов каждой модели с запуска сервера, включая очередь. P95 — время, в которое укладываются 95% вызовов. Первый текст измеряется в потоковом чате.</p>
      <div className="admin-table-wrap" tabIndex={0} role="region" aria-label="Скорость моделей">
        <table className="admin-table">
          <thead><tr>{['Провайдер и модель', 'Вызовы', 'Ошибки', 'Исправления', 'Резервные вызовы', 'Очередь P95', 'Первый текст P95', 'Всего P95'].map(title => <th scope="col" key={title}>{title}</th>)}</tr></thead>
          <tbody>{metrics.providers.map(row => <tr key={JSON.stringify([row.provider, row.model])}>
            <th scope="row">{row.provider} · {row.model}</th>
            <td>{row.attempts}</td><td>{row.errors} ({number.format(100 * row.errors / row.attempts)}%)</td>
            <td>{row.repairs}</td>
            <td>{row.fallback_attempts}</td>
            <td>{number.format(row.queue_p95_ms)} мс</td>
            <td>{row.first_text_p95_ms == null ? '—' : number.format(row.first_text_p95_ms) + ' мс'}</td>
            <td>{number.format(row.p95_ms)} мс</td>
          </tr>)}</tbody>
        </table>
      </div>
    </section>}
    <p className="admin-note">Создано за период и сейчас доступно {metrics.retained_projects_created}. Всего сохранённых проектов {metrics.retained_projects_total}.</p>
    <p className="admin-note">Дни по {metrics.timezone}. Ошибки считаются среди завершённых попыток с вызовом модели. Среднее время включает подготовку и повторный синтез. <code>0 / 0</code> — зафиксированный нулевой расход; «Нет замера (до учёта токенов)» — старые вызовы без счётчика; «—» — запросов не было.</p>
    <div className="admin-table-wrap" tabIndex={0} role="region" aria-label="Таблица активности ИИ-провайдеров">
      <table className="admin-table">
        <thead><tr><th scope="col">Дата</th><th scope="col">Новые / повторы</th><th scope="col">Вызовы модели</th><th scope="col">Ошибки</th><th scope="col">Токены входа / выхода</th><th scope="col">Среднее время</th></tr></thead>
        <tbody>{metrics.days.map(day => {
          const tokenUsage = formatTokenUsageCell(
            day.prompt_tokens,
            day.completion_tokens,
            day.measured_attempts,
            day.attempts,
          )
          return <tr key={day.day}>
            <td>{day.day}</td><td>{day.new_requests} / {day.retries}</td><td>{day.model_requests}</td>
            <td>{day.attempts ? `${day.errors} / ${day.attempts} (${number.format(day.errors / day.attempts * 100)} %)` : '—'}</td>
            <td className={tokenUsage.state === 'unmeasured' ? 'admin-token-unmeasured' : undefined}>
              {tokenUsage.primary}<br /><small>{tokenUsage.secondary}</small>
            </td>
            <td>{day.avg_response_ms == null ? '—' : `${number.format(day.avg_response_ms / 1000)} с`}</td>
          </tr>
        })}</tbody>
      </table>
    </div>
    <h3>Причины ошибок за период</h3>
    {Object.keys(metrics.errors_by_code).length
      ? <ul className="admin-error-list">{Object.entries(metrics.errors_by_code).map(([code, count]) => <li key={code}>{code} — {count}</li>)}</ul>
      : <p className="admin-note">Ошибок нет.</p>}
  </>
}

export function AdminMetrics() {
  const [metrics, setMetrics] = useState<Metrics | null>(null)
  const [days, setDays] = useState(14)
  const [error, setError] = useState('')

  useEffect(() => {
    const request = new AbortController()
    void apiRequest<Metrics>(`/admin/metrics?days=${days}`, { signal: request.signal })
      .then(value => { if (!request.signal.aborted) setMetrics(value) })
      .catch(reason => {
        if (!request.signal.aborted) setError(errorMessage(reason, 'Не удалось загрузить статистику.'))
      })
    return () => request.abort()
  }, [days])

  return <section className="admin-section" aria-labelledby="admin-metrics">
    <div className="admin-section-header">
      <h2 id="admin-metrics">Активность и ИИ</h2>
      <label className="admin-inline-field">Период <select className="admin-select" value={days} onChange={event => {
        setError('')
        setMetrics(null)
        setDays(Number(event.target.value))
      }}>
        {[7, 14, 30, 90].map(value => <option key={value} value={value}>{value} дней</option>)}
      </select></label>
    </div>
    {error && <p className="support-alert" role="alert">{error}</p>}
    {!metrics && !error && <p className="support-status" role="status">Загрузка…</p>}
    {metrics && <AdminMetricsContent metrics={metrics} />}
  </section>
}

export function AnnouncementEditor() {
  const [title, setTitle] = useState('')
  const [body, setBody] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await apiRequest('/admin/announcements', { method: 'POST', body: { title: title.trim(), text: body.trim() } })
      setTitle('')
      setBody('')
      setNotice('Объявление опубликовано для всех пользователей.')
    } catch (reason) {
      setError(errorMessage(reason, 'Не удалось опубликовать объявление.'))
    } finally { setBusy(false) }
  }

  return <section className="admin-section" aria-labelledby="announcement-heading">
    <form className="admin-form" onSubmit={publish}>
      <h2 id="announcement-heading">Объявление для всех пользователей</h2>
      <Field id="announcement-title" label="Заголовок" value={title} maxLength={100}
        required onChange={event => setTitle(event.target.value)} />
      <label className="admin-field-label">Текст объявления <textarea className="admin-textarea" value={body} maxLength={2000}
        required onChange={event => setBody(event.target.value)} /></label>
      <PrimaryButton type="submit" disabled={busy || !title.trim() || !body.trim()}>Опубликовать</PrimaryButton>
      {notice && <p className="admin-notice-ok" role="status">{notice}</p>}
      {error && <p className="support-alert" role="alert">{error}</p>}
    </form>
  </section>
}
