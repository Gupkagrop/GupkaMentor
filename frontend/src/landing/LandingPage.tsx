import { useEffect, useRef, useState, type MouseEvent } from 'react'
import { MotionConfig, motion, useReducedMotion, useScroll, useTransform } from 'motion/react'
import {
  ArrowDown,
  ArrowRight,
  Menu,
  Minus,
  Moon,
  Plus,
  Sun,
  X,
} from 'lucide-react'
import '@fontsource/eb-garamond/cyrillic-400.css'
import '@fontsource/eb-garamond/latin-400.css'
import '@fontsource/eb-garamond/cyrillic-500.css'
import '@fontsource/eb-garamond/latin-500.css'
import '@fontsource/ibm-plex-mono/cyrillic-400.css'
import '@fontsource/ibm-plex-mono/latin-400.css'
import '@fontsource/ibm-plex-mono/cyrillic-500.css'
import '@fontsource/ibm-plex-mono/latin-500.css'
import heroRooftop from './assets/hero-rooftop.jpg'
import storyWorkshop from './assets/story-workshop.jpg'
import { InteractiveWorkspaceDemo, type StageId } from './InteractiveWorkspaceDemo'
import { StoryAccordion } from './StoryAccordion'
import { BentoSection } from './BentoSection'
import {
  DiscoveryWordGrid,
  FooterGrassFringe,
  HeroMosaicDissolve,
} from './PixelTransitions'
import {
  EDITORIAL_COLUMNS,
  FAQ_ITEMS,
  FOOTER_LEGAL_LINKS,
  FOOTER_PRODUCT_LINKS,
  FOOTER_SECURITY_NOTE,
  HERO_COPY,
  HERO_NOTICES,
  LANDING_NAV_ITEMS,
} from './landingData'
import './landing.css'

export type LandingPageProps = {
  isAuthenticated?: boolean
  authLoading?: boolean
  userName?: string
  onNavigate?: (path: string) => void
}

type LandingTheme = 'light' | 'dark'

const THEME_COOKIE_NAME = 'gm_theme'

function readInitialTheme(): LandingTheme {
  if (typeof document === 'undefined') return 'light'
  try {
    const match = document.cookie.match(/(?:^|;\s*)gm_theme=(dark|light)(?:;|$)/)
    return match?.[1] === 'dark' ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

function writeThemeCookie(next: LandingTheme): void {
  if (typeof document === 'undefined') return
  try {
    const secure = typeof window !== 'undefined' && window.location?.protocol === 'https:' ? '; Secure' : ''
    document.cookie = `${THEME_COOKIE_NAME}=${next}; Path=/; Max-Age=31536000; SameSite=Lax${secure}`
  } catch {
    // Cookie могут быть ограничены политикой браузера
  }
}

export function LandingPage({
  isAuthenticated = false,
  authLoading = false,
  userName,
  onNavigate,
}: LandingPageProps) {
  const [theme, setTheme] = useState<LandingTheme>(readInitialTheme)
  const [activeStageId, setActiveStageId] = useState<StageId>('sprint')
  const [isScrolled, setIsScrolled] = useState(false)
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const heroRef = useRef<HTMLElement>(null)
  const shouldReduceMotion = useReducedMotion()

  const { scrollYProgress } = useScroll({
    target: heroRef,
    offset: ['start start', 'end start'],
  })
  const parallaxY = useTransform(scrollYProgress, [0, 1], shouldReduceMotion ? [0, 0] : [0, 72])

  useEffect(() => {
    if (typeof window === 'undefined') return
    const syncScroll = () => {
      const heroBottom = heroRef.current?.getBoundingClientRect().bottom
      if (typeof heroBottom === 'number') {
        setIsScrolled(heroBottom <= 96 || window.scrollY > 36)
      } else {
        setIsScrolled(window.scrollY > 36)
      }
    }
    syncScroll()
    window.addEventListener('scroll', syncScroll, { passive: true })
    window.addEventListener('resize', syncScroll, { passive: true })
    let observer: IntersectionObserver | null = null
    if ('IntersectionObserver' in window && heroRef.current) {
      observer = new IntersectionObserver(syncScroll, {
        threshold: [0, 0.1, 0.9, 1],
      })
      observer.observe(heroRef.current)
    }
    return () => {
      window.removeEventListener('scroll', syncScroll)
      window.removeEventListener('resize', syncScroll)
      observer?.disconnect()
    }
  }, [])

  useEffect(() => {
    if (!mobileMenuOpen || typeof window === 'undefined') return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMobileMenuOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [mobileMenuOpen])

  const handleNavigate = (path: string) => {
    setMobileMenuOpen(false)
    if (onNavigate) {
      onNavigate(path)
    } else if (typeof window !== 'undefined') {
      window.location.assign(path)
    }
  }

  const handleInternalLink = (path: string) => (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) {
      return
    }
    event.preventDefault()
    handleNavigate(path)
  }

  const scrollToSection = (selector: string) => {
    setMobileMenuOpen(false)
    if (typeof document === 'undefined') return
    const target = document.querySelector(selector)
    if (target) {
      target.scrollIntoView({ behavior: shouldReduceMotion ? 'auto' : 'smooth', block: 'start' })
    }
  }

  const handleAnchorLink = (selector: string) => (event: MouseEvent<HTMLAnchorElement>) => {
    event.preventDefault()
    scrollToSection(selector)
  }

  const toggleTheme = () => {
    setTheme(prev => {
      const next: LandingTheme = prev === 'light' ? 'dark' : 'light'
      writeThemeCookie(next)
      return next
    })
  }

  const handleSelectStoryStage = (stageId: string) => {
    const allowed: readonly StageId[] = ['ikr', 'research', 'smarter', 'lean-canvas', 'story-map', 'backlog', 'sprint']
    const nextStage = allowed.find(item => item === stageId) ?? 'sprint'
    setActiveStageId(nextStage)
    scrollToSection('#demo')
    if (typeof window !== 'undefined' && typeof document !== 'undefined') {
      window.setTimeout(() => {
        document.getElementById(`gm-demo-tab-${nextStage}`)?.focus({ preventScroll: true })
      }, shouldReduceMotion ? 0 : 120)
    }
  }

  const themeLabel = theme === 'light' ? 'Включить тёмную тему' : 'Включить светлую тему'
  const ctaPrimaryPath = isAuthenticated ? '/projects' : '/register'
  const ctaPrimaryLabel = isAuthenticated ? 'Мои проекты' : 'Начать проект'
  const demoCtaLabel = isAuthenticated ? 'Открыть проекты' : 'Начать свой проект'
  const footerProductLinks = isAuthenticated
    ? [
        { label: 'Мои проекты', href: '/projects' },
        { label: 'Вопросы и ответы', href: '/faq' },
      ]
    : FOOTER_PRODUCT_LINKS

  return (
    <MotionConfig reducedMotion="user">
      <div className="gm-landing" data-theme={theme}>
        <a href="#main-content" className="gm-skip-link">
          Перейти к содержимому
        </a>

        {/* Фиксированная адаптивная шапка */}
        <header
          className={`gm-header${isScrolled ? ' is-scrolled' : ''}${mobileMenuOpen ? ' is-menu-open' : ''}`}
        >
          <div className="gm-header-inner">
            <a
              href="/"
              className="gm-wordmark"
              onClick={handleInternalLink('/')}
              aria-label="GupkaMentor — на главную"
            >
              GupkaMentor
            </a>

            <nav className="gm-nav-desktop" aria-label="Разделы страницы">
              <div className="gm-nav-tabs">
                {LANDING_NAV_ITEMS.map(item => (
                  <a
                    key={item.href}
                    href={item.href}
                    className="gm-nav-tab"
                    onClick={handleAnchorLink(item.href)}
                  >
                    {item.label}
                  </a>
                ))}
              </div>

              <div className="gm-nav-actions">
                <button
                  type="button"
                  className="gm-theme-toggle"
                  onClick={toggleTheme}
                  aria-label={themeLabel}
                  aria-pressed={theme === 'dark'}
                  title={themeLabel}
                >
                  {theme === 'light' ? <Moon size={16} aria-hidden="true" /> : <Sun size={16} aria-hidden="true" />}
                </button>

                {authLoading ? (
                  <span className={isScrolled ? 'gm-key-dark' : 'gm-key-light'} aria-busy="true">
                    Загрузка…
                  </span>
                ) : isAuthenticated ? (
                  <a
                    href="/projects"
                    className={isScrolled ? 'gm-key-dark' : 'gm-key-light'}
                    onClick={handleInternalLink('/projects')}
                    title={userName ? `Войти в кабинет (${userName})` : 'Перейти к проектам'}
                  >
                    Мои проекты
                  </a>
                ) : (
                  <>
                    <a
                      href="/login"
                      className={isScrolled ? 'gm-nav-login' : 'gm-key-glass'}
                      onClick={handleInternalLink('/login')}
                    >
                      Войти
                    </a>
                    <a
                      href="/register"
                      className={isScrolled ? 'gm-key-dark' : 'gm-key-light'}
                      onClick={handleInternalLink('/register')}
                    >
                      Начать проект
                    </a>
                  </>
                )}
              </div>
            </nav>

            {/* Мобильные контролы (< 960px) */}
            <div className="gm-nav-mobile-controls">
              <button
                type="button"
                className="gm-theme-toggle"
                onClick={toggleTheme}
                aria-label={themeLabel}
                aria-pressed={theme === 'dark'}
              >
                {theme === 'light' ? <Moon size={16} aria-hidden="true" /> : <Sun size={16} aria-hidden="true" />}
              </button>
              <button
                type="button"
                className="gm-mobile-menu-btn"
                onClick={() => setMobileMenuOpen(prev => !prev)}
                aria-label={mobileMenuOpen ? 'Закрыть меню' : 'Открыть меню'}
                aria-expanded={mobileMenuOpen}
                aria-controls="gm-mobile-drawer"
              >
                {mobileMenuOpen ? <X size={19} aria-hidden="true" /> : <Menu size={19} aria-hidden="true" />}
              </button>
            </div>
          </div>

          {mobileMenuOpen && (
            <div id="gm-mobile-drawer" className="gm-mobile-drawer" role="dialog" aria-label="Меню навигации">
              <nav className="gm-mobile-drawer-nav" aria-label="Мобильные разделы">
                {LANDING_NAV_ITEMS.map(item => (
                  <a
                    key={item.href}
                    href={item.href}
                    className="gm-mobile-link"
                    onClick={handleAnchorLink(item.href)}
                  >
                    {item.label}
                  </a>
                ))}
              </nav>
              <div className="gm-mobile-drawer-actions">
                {!authLoading && !isAuthenticated && (
                  <a
                    href="/login"
                    className="gm-key-light gm-mobile-full-btn"
                    onClick={handleInternalLink('/login')}
                  >
                    Войти
                  </a>
                )}
                {!authLoading && (
                  <a
                    href={ctaPrimaryPath}
                    className="gm-key-dark gm-mobile-full-btn"
                    onClick={handleInternalLink(ctaPrimaryPath)}
                  >
                    {ctaPrimaryLabel}
                  </a>
                )}
              </div>
            </div>
          )}
        </header>

        <main id="main-content">
          {/* 1. Hero — солнечная терраса с чистым небом слева и уведомлениями справа */}
          <section ref={heroRef} className="gm-hero" aria-label="Вступление">
            <motion.div className="gm-hero-media" style={{ y: parallaxY }}>
              <img
                src={heroRooftop}
                alt="Солнечная терраса-мастерская на крыше города с садом, бассейном и рабочим столом"
                width={1344}
                height={756}
                fetchPriority="high"
                decoding="async"
                className="gm-hero-img"
              />
            </motion.div>

            <div className="gm-hero-scrim" aria-hidden="true" />

            <div className="gm-hero-stage">
              <div className="gm-hero-copy">
                <h1 className="gm-hero-title">{HERO_COPY.title}</h1>
                <p className="gm-hero-support">{HERO_COPY.support}</p>
                <div className="gm-hero-actions">
                  {authLoading ? (
                    <a href="#demo" className="gm-key-light" onClick={handleAnchorLink('#demo')}>
                      {HERO_COPY.secondaryCta}
                    </a>
                  ) : (
                    <>
                      <a
                        href={ctaPrimaryPath}
                        className="gm-key-light"
                        onClick={handleInternalLink(ctaPrimaryPath)}
                      >
                        {isAuthenticated ? 'Мои проекты' : HERO_COPY.primaryCta}
                      </a>
                      <a
                        href="#demo"
                        className="gm-key-glass"
                        onClick={handleAnchorLink('#demo')}
                      >
                        {HERO_COPY.secondaryCta}
                      </a>
                    </>
                  )}
                </div>
              </div>

              {/* Стек уведомлений над садом в правом нижнем секторе */}
              <ul className="gm-hero-notices" aria-label="Примеры статусов ИИ-наставника">
                {HERO_NOTICES.map((notice, index) => (
                  <li
                    key={notice.id}
                    className="gm-hero-notice"
                    style={{ animationDelay: `${0.16 + index * 0.13}s` }}
                  >
                    <span className={`gm-notice-dot is-${notice.tone}`} aria-hidden="true" />
                    <span className="gm-notice-body">
                      <span className="gm-notice-title">{notice.title}</span>
                      <span className="gm-notice-meta">{notice.meta}</span>
                    </span>
                  </li>
                ))}
              </ul>
            </div>

            <a
              href="#demo"
              className="gm-hero-pill"
              onClick={handleAnchorLink('#demo')}
            >
              <span>{HERO_COPY.scrollPill}</span>
              <ArrowDown size={13} aria-hidden="true" />
            </a>

            <HeroMosaicDissolve />
          </section>

          {/* 2. Обзор рабочего пространства (#demo) */}
          <section id="demo" className="gm-section gm-overview" aria-labelledby="gm-overview-title">
            <div className="gm-marketing-container">
              <div className="gm-section-header is-centered">
                <h2 id="gm-overview-title" className="gm-heading-two-tone">
                  Один кабинет для всей разработки.
                  <span className="gm-tone-faint"> ИИ-наставник держит контекст.</span>
                </h2>
                <p className="gm-section-lead">
                  Переключайтесь между семью разделами PDLC, проверяйте ссылки на источники и подтверждайте черновики одной кнопкой.
                </p>
              </div>

              <div className="gm-overview-demo-wrap">
                <InteractiveWorkspaceDemo
                  activeStageId={activeStageId}
                  onActiveStageChange={setActiveStageId}
                  ctaHref={ctaPrimaryPath}
                  ctaLabel={demoCtaLabel}
                  onNavigate={handleNavigate}
                />
              </div>

              <div className="gm-editorial-grid">
                {EDITORIAL_COLUMNS.map(column => (
                  <div key={column.id} className="gm-editorial-col">
                    <p className="gm-editorial-text">
                      <strong className="gm-editorial-lead">{column.lead}</strong>{' '}
                      {column.body}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* 3. Пошаговые этапы (#stages) */}
          <section id="stages" className="gm-section gm-stories" aria-labelledby="gm-stories-title">
            <div className="gm-marketing-container">
              <div className="gm-section-header is-centered">
                <h2 id="gm-stories-title" className="gm-heading-two-tone">
                  От сырой идеи до активного спринта.
                  <span className="gm-tone-faint"> Шаг за шагом с проверкой фактов.</span>
                </h2>
              </div>
            </div>

            <div className="gm-stories-wrap">
              <StoryAccordion onSelectStage={handleSelectStoryStage} />
            </div>
          </section>

          {/* 4. Асимметричная секция возможностей (#features) */}
          <section id="features" className="gm-section gm-bento" aria-label="Возможности платформы">
            <div className="gm-marketing-container">
              <BentoSection />
            </div>
          </section>

          {/* 5. Матрица находок PDLC */}
          <section className="gm-section gm-discovery-section" aria-labelledby="gm-discovery-title">
            <div className="gm-marketing-container">
              <div className="gm-section-header is-centered">
                <h2 id="gm-discovery-title" className="gm-heading-small-two-tone">
                  От формулировки ИКР до готового спринта.
                  <span className="gm-tone-faint"> Все методы PDLC в одном потоке.</span>
                </h2>
              </div>

              <DiscoveryWordGrid />
            </div>
          </section>

          {/* 6. Компактный FAQ на семантических <details> */}
          <section id="faq" className="gm-section gm-faq-section" aria-labelledby="gm-faq-title">
            <div className="gm-faq-container">
              <div className="gm-section-header is-centered">
                <h2 id="gm-faq-title" className="gm-heading-small-two-tone">
                  Частые вопросы.
                  <span className="gm-tone-faint"> Коротко о данных и работе ИИ.</span>
                </h2>
              </div>

              <div className="gm-faq-list">
                {FAQ_ITEMS.map((item, index) => (
                  <details
                    key={item.id}
                    className="gm-faq-item"
                    open={index === 0}
                  >
                    <summary className="gm-faq-summary">
                      <span className="gm-faq-question">{item.question}</span>
                      <span className="gm-faq-toggle" aria-hidden="true">
                        <Plus className="gm-faq-icon-plus" size={16} strokeWidth={1.5} />
                        <Minus className="gm-faq-icon-minus" size={16} strokeWidth={1.5} />
                      </span>
                    </summary>
                    <div className="gm-faq-answer">
                      <p>{item.answer}</p>
                    </div>
                  </details>
                ))}
              </div>
            </div>
          </section>
        </main>

        {/* 7. Завершающая сцена и компактный футер */}
        <footer className="gm-footer">
          <div className="gm-footer-grid-bg" aria-hidden="true" />
          <div className="gm-marketing-container gm-footer-layout">
            <div className="gm-footer-left">
              <h2 className="gm-heading-two-tone gm-footer-title">
                Сохраните фокус команды.
                <span className="gm-tone-faint"> GupkaMentor подготовит первый черновик.</span>
              </h2>

              <div className="gm-footer-links-cluster">
                <div className="gm-footer-primary-links">
                  {footerProductLinks.map(link => (
                    <a
                      key={link.href}
                      href={link.href}
                      className="gm-footer-link"
                      onClick={handleInternalLink(link.href)}
                    >
                      {link.label}
                    </a>
                  ))}
                </div>

                <div className="gm-footer-legal-links">
                  {FOOTER_LEGAL_LINKS.map(link => (
                    <a
                      key={link.href}
                      href={link.href}
                      className="gm-footer-link is-muted"
                      onClick={handleInternalLink(link.href)}
                    >
                      {link.label}
                    </a>
                  ))}
                </div>

                <p className="gm-footer-security">{FOOTER_SECURITY_NOTE}</p>
              </div>
            </div>

            <div className="gm-closing-card">
              <div className="gm-closing-card-inner">
                <img
                  src={storyWorkshop}
                  alt="Светлая мастерская с арочными окнами, макетами и роборуками за работой"
                  width={864}
                  height={1152}
                  loading="lazy"
                  decoding="async"
                  className="gm-closing-card-img"
                />
                <div className="gm-closing-card-scrim" aria-hidden="true" />
                <div className="gm-closing-card-panel">
                  <p className="gm-closing-card-title">
                    {isAuthenticated
                      ? 'Вернитесь к своим проектам'
                      : 'Начните первый проект за 2 минуты'}
                  </p>
                  <a
                    href={ctaPrimaryPath}
                    className="gm-key-light gm-closing-card-cta"
                    onClick={handleInternalLink(ctaPrimaryPath)}
                  >
                    <span>{isAuthenticated ? 'Открыть кабинет' : 'Создать проект'}</span>
                    <ArrowRight size={15} aria-hidden="true" />
                  </a>
                </div>
              </div>
            </div>
          </div>

          <FooterGrassFringe />
        </footer>
      </div>
    </MotionConfig>
  )
}
