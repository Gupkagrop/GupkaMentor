import { useEffect, useState } from 'react'
import { consent, refreshAnalytics } from './analytics'
import { BackLink, SupportPageLayout, type HeaderAccountProps } from './ui'

export const PILOT_DOCUMENT_VERSION = '2026-12'
export const DEFAULT_OPERATOR_NAME = 'GupkaMentor'
export const DEFAULT_OPERATOR_CONTACT =
  'через страницу вопросов и ответов (/faq) или мейнтейнера проекта'

export type PilotOperator = {
  name: string
  contact: string
}

export function resolvePilotOperator(
  env: { VITE_OPERATOR_NAME?: string; VITE_OPERATOR_CONTACT?: string } = import.meta.env ?? {},
): PilotOperator {
  const name = env.VITE_OPERATOR_NAME?.trim() || DEFAULT_OPERATOR_NAME
  const contact = env.VITE_OPERATOR_CONTACT?.trim() || DEFAULT_OPERATOR_CONTACT
  return { name, contact }
}

export type LegalSection = {
  id: string
  heading: string
  text: string
}

export function buildLegalDocuments(operator: PilotOperator = resolvePilotOperator()) {
  const termsSections = [
    {
      id: 'terms-service',
      heading: 'Назначение сервиса',
      text: 'GupkaMentor — AI-native PDLC-тренер и рабочее пространство для продуктовых команд: он помогает планировать продукт, вести материалы и обсуждать решения с ИИ-наставником. Результаты генерации следует проверять перед применением.',
    },
    {
      id: 'terms-materials',
      heading: 'Материалы и обезличивание данных',
      text: 'Используйте только материалы, которыми вправе делиться с командой и сервисом. Обезличивайте имена, телефоны, почту и другие персональные данные респондентов перед загрузкой интервью и опросов.',
    },
    {
      id: 'terms-confidentiality',
      heading: 'Конфиденциальность команды и 152-ФЗ',
      text: 'Сохраняйте конфиденциальность рабочих материалов команды. Распространяйте общие проекты, интервью и результаты работы только с согласия их участников и соблюдайте требования 152-ФЗ при работе с чужими данными.',
    },
    {
      id: 'terms-access',
      heading: 'Доступ к аккаунту и поддержка',
      text: `Защищайте пароль и обращайтесь за поддержкой ${operator.contact}. Временное ограничение доступа возможно при нарушении правил сервиса или для защиты аккаунта; причина и срок показываются при входе.`,
    },
  ] as const

  const privacySections = [
    {
      id: 'privacy-operator',
      heading: 'Оператор и контакты',
      text: `Оператор сервиса: ${operator.name}. Контакт для обращений по данным и отзыву согласия: ${operator.contact}.`,
    },
    {
      id: 'privacy-data',
      heading: 'Обрабатываемые данные',
      text: 'Сервис обрабатывает данные аккаунта (имя, email, логин, при желании — аватар), состав команды, рабочие материалы и диалоги. Они используются для входа, совместной работы в проектах, ответов ИИ-наставника и защиты от злоупотреблений. С отдельного согласия Яндекс Метрика и Google Analytics получают технические данные браузера, IP-адрес, сведения о посещении разделов и выполнении действий. Google может обрабатывать данные за рубежом. Изменить выбор можно на странице /cookies.',
    },
    {
      id: 'privacy-ai',
      heading: 'Передача контекста в LLM API',
      text: 'При обращении к живому ИИ-наставнику формулировка запроса, обезличенный контекст проекта и текст прочитанных фрагментов материалов передаются в подключённый LLM API как загружены (поэтому ПДн респондентов необходимо удалить до загрузки). Логины, email, пароли, ключи доступа и иные ПДн аккаунтов участников в инструменты модели не передаются.',
    },
    {
      id: 'privacy-account',
      heading: 'Почтовые коды и удаление аккаунта',
      text: 'При подтверждении почты или восстановлении пароля почтовый сервис Resend получает только адрес получателя и письмо с одноразовым кодом. Удалить аккаунт можно самостоятельно в настройках профиля или через контакт поддержки.',
    },
  ] as const

  const consentSections = [
    {
      id: 'consent-scope',
      heading: 'Состав данных и цель обработки',
      text: `При регистрации в GupkaMentor вы разрешаете оператору сервиса (${operator.name}) обрабатывать указанные вами имя, email, логин и загруженный аватар в целях входа, управления аккаунтом и командной работы в проектах.`,
    },
    {
      id: 'consent-term',
      heading: 'Действия, срок и отзыв согласия',
      text: `Обработка включает запись, хранение, обновление, обезличивание и удаление этих данных на весь срок использования сервиса до удаления аккаунта или отзыва согласия (${operator.contact}). Подробности работы с ИИ-моделью и материалами указаны в политике конфиденциальности.`,
    },
  ] as const

  return {
    terms: {
      title: 'Пользовательское соглашение',
      sections: termsSections,
      paragraphs: termsSections.map(section => section.text),
    },
    privacy: {
      title: 'Политика конфиденциальности',
      sections: privacySections,
      paragraphs: privacySections.map(section => section.text),
    },
    consent: {
      title: 'Согласие на обработку персональных данных',
      sections: consentSections,
      paragraphs: consentSections.map(section => section.text),
    },
    cookies: {
      title: 'Файлы cookie и данные браузера',
      sections: [] as readonly LegalSection[],
      paragraphs: [
        'Cookie gm_analytics запоминает выбор на 180 дней. Старый gm_cookie_notice не считается согласием. Тема хранится в gm_theme до 365 дней, токен входа — в хранилище браузера до выхода или сброса сессии.',
        'Если разрешить аналитику, Яндекс Метрика и Google Analytics могут сохранять идентификаторы браузера (_ym_*, _ga*). Мы измеряем посещения разделов, регистрацию, создание проекта и получение ответов наставника. Текст сообщений, адрес электронной почты и ключи в события не включаются. Отказ остановит дальнейший сбор. Уже сохранённые cookie можно удалить в настройках браузера.',
      ],
    },
  } as const
}

export const legalDocuments = buildLegalDocuments()

export type LegalDocument = keyof typeof legalDocuments

export function LegalLinks({ active }: { active?: LegalDocument | 'faq' } = {}) {
  return (
    <nav className="legal-links" aria-label="Правовые документы">
      <div className="legal-links-row">
        <a href="/terms" aria-current={active === 'terms' ? 'page' : undefined}>Соглашение</a>
        <a href="/privacy" aria-current={active === 'privacy' ? 'page' : undefined}>Конфиденциальность</a>
      </div>
      <div className="legal-links-row">
        <a href="/consent" aria-current={active === 'consent' ? 'page' : undefined}>Согласие</a>
        <a href="/cookies" aria-current={active === 'cookies' ? 'page' : undefined}>Cookie</a>
        <a href="/faq" aria-current={active === 'faq' ? 'page' : undefined}>FAQ</a>
      </div>
    </nav>
  )
}

export function LegalReturnActions({
  profile,
  showTopLink = false,
}: {
  profile?: HeaderAccountProps['profile']
  showTopLink?: boolean
}) {
  return (
    <div className="legal-return">
      {profile ? (
        <a className="support-secondary-link" href="/projects">К проектам</a>
      ) : (
        <>
          <a className="support-secondary-link" href="/login">Вернуться к входу</a>
          <a className="support-secondary-link" href="/register">К регистрации</a>
        </>
      )}
      {showTopLink && (
        <a className="support-secondary-link" href="#document-top">Наверх</a>
      )}
    </div>
  )
}

export function LegalPage({
  document,
  operator,
  profile,
  onProjects,
  onLogout,
  onProfileChange,
  onAccountDeleted,
}: HeaderAccountProps & {
  document: LegalDocument
  operator?: PilotOperator
}) {
  const activeOperator = operator ?? resolvePilotOperator()
  const docs = operator ? buildLegalDocuments(activeOperator) : legalDocuments
  const { title, sections, paragraphs } = docs[document]
  const fromRegistration = typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('from') === 'registration'
  return (
    <SupportPageLayout
      profile={profile}
      onProjects={onProjects}
      onLogout={onLogout}
      onProfileChange={onProfileChange}
      onAccountDeleted={onAccountDeleted}
      showPublicFooter
      publicAction={!profile ? <a className="header-action header-action--link" href="/login">Войти</a> : undefined}
    >
      <article id="document-top" className="project-card legal-document support-card">
        <BackLink href={profile ? '/projects' : '/login'} label={profile ? 'К проектам' : 'Ко входу'} />
        <h1>{title}</h1>
        {document !== 'cookies' && <div className="legal-document-meta">
          <p role="status">Действующая редакция GupkaMentor.</p>
          <p>Редакция {PILOT_DOCUMENT_VERSION} · Оператор: {activeOperator.name}</p>
        </div>}
        {sections.length > 0 && (
          <nav className="legal-toc" aria-label="Содержание документа">
            <p className="legal-toc-title">Содержание</p>
            <ol className="legal-toc-list">
              {sections.map(section => (
                <li key={section.id}>
                  <a href={`#${section.id}`}>{section.heading}</a>
                </li>
              ))}
            </ol>
          </nav>
        )}
        <div className="legal-document-body">
          {sections.length > 0
            ? sections.map(section => (
                <section key={section.id} id={section.id} className="legal-section">
                  <h2>{section.heading}</h2>
                  <p>{section.text}</p>
                </section>
              ))
            : paragraphs.map(paragraph => <p key={paragraph}>{paragraph}</p>)}
        </div>
        {document === 'cookies' && <AnalyticsChoice settings />}
        <LegalLinks active={document} />
        {fromRegistration && <p className="legal-return-hint">Вернитесь на вкладку регистрации, чтобы продолжить заполнение формы.</p>}
        <LegalReturnActions profile={profile} showTopLink={sections.length > 0} />
      </article>
    </SupportPageLayout>
  )
}

export function CookieNotice() {
  return <AnalyticsChoice />
}

function AnalyticsChoice({ settings = false }: { settings?: boolean }) {
  const [choice, setChoice] = useState(() => typeof document === 'undefined' ? undefined : consent(document.cookie))
  useEffect(() => {
    function sync() {
      setChoice(consent(document.cookie))
      refreshAnalytics()
    }
    window.addEventListener('gm-consent', sync)
    const channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel('gm-consent') : null
    channel?.addEventListener('message', sync)
    window.addEventListener('focus', sync)
    window.addEventListener('pageshow', sync)
    return () => {
      window.removeEventListener('gm-consent', sync)
      channel?.close()
      window.removeEventListener('focus', sync)
      window.removeEventListener('pageshow', sync)
    }
  }, [])

  function choose(allow: boolean) {
    const secure = window.location.protocol === 'https:' ? '; Secure' : ''
    document.cookie = `gm_analytics=${allow ? 'yes' : 'no'}; Path=/; Max-Age=15552000; SameSite=Lax${secure}`
    window.dispatchEvent(new Event('gm-consent'))
    if (typeof BroadcastChannel === 'function') {
      const channel = new BroadcastChannel('gm-consent')
      channel.postMessage('sync')
      channel.close()
    }
  }

  if (!settings && (choice !== undefined || typeof location === 'undefined' || location.pathname === '/cookies')) return null
  return (
    <aside className={settings ? 'analytics-settings' : 'cookie-notice'} aria-label="Настройки аналитики">
      {settings
        ? <p role="status">{choice ? 'Аналитика разрешена' : 'Аналитика выключена'}</p>
        : <p>Разрешить Яндекс Метрике и Google Analytics использовать cookie для статистики посещений и действий? <a href="/cookies">Подробнее</a></p>}
      <div className="analytics-actions">
        <button type="button" className="primary-button" onClick={() => choose(false)}>Отказаться</button>
        <button type="button" className="primary-button" onClick={() => choose(true)}>Разрешить</button>
      </div>
    </aside>
  )
}
