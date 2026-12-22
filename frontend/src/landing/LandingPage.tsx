import { useEffect, useRef, useState, type MouseEvent } from 'react'
import { MotionConfig, motion, useReducedMotion, useScroll, useTransform } from 'motion/react'
import {
  Play,
  CalendarCheck,
  ShieldCheck,
  Target,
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
import mobileObservatory from './assets/hero-mobile.webp'
import heroObservatory from './assets/hero-observatory.webp'
import closingLighthouse from './assets/closing-lighthouse.webp'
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
  const menuButton = useRef<HTMLButtonElement>(null)
  const heroRef = useRef<HTMLElement>(null)
  const overviewRef = useRef<HTMLElement>(null)
  const closingCardRef = useRef<HTMLDivElement>(null)
  const shouldReduceMotion = useReducedMotion()

  const { scrollYProgress } = useScroll({
    target: heroRef,
    offset: ['start start', 'end start'],
  })
  const copyOpacity = useTransform(() => Math.max(0, 1 - scrollYProgress.get() * 2.55))
  const copyVisibility = useTransform(copyOpacity, value => value < 0.05 ? 'hidden' : 'visible')
  const pillOpacity = useTransform(scrollYProgress, [0.03, 0.18], [1, 0])
  const pillVisibility = useTransform(pillOpacity, value => value < 0.05 ? 'hidden' : 'visible')
  const parallaxY = useTransform(scrollYProgress, [0, 1], shouldReduceMotion ? [0, 0] : [0, -26])
  const parallaxScale = useTransform(scrollYProgress, [0, 1], shouldReduceMotion ? [1, 1] : [1, 1.09])

  const { scrollYProgress: closingProgress } = useScroll({
    target: closingCardRef,
    offset: ['start end', 'end start'],
  })
  const cloudsX = useTransform(closingProgress, [0, 1], ['-20%', '35%'])
  const closingImgY = useTransform(closingProgress, [0, 1], shouldReduceMotion ? [0, 0] : [-18, 18])

  useEffect(() => {
    if (typeof window === 'undefined') return
    const syncScroll = () => {
      const top = overviewRef.current?.getBoundingClientRect().top
      setIsScrolled(top !== undefined && top <= 176)
    }
    syncScroll()
    window.addEventListener('scroll', syncScroll, { passive: true })
    window.addEventListener('resize', syncScroll, { passive: true })
    return () => {
      window.removeEventListener('scroll', syncScroll)
      window.removeEventListener('resize', syncScroll)
    }
  }, [])

  useEffect(() => {
    if (!mobileMenuOpen || typeof window === 'undefined') return
    const desktop = window.matchMedia('(min-width: 961px)')
    const close = () => setMobileMenuOpen(false)
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      close()
      menuButton.current?.focus()
    }
    const dismissOutside = (event: Event) => {
      if (event.target instanceof Element && !event.target.closest('.gm-header')) close()
    }
    desktop.addEventListener('change', close)
    document.addEventListener('pointerdown', dismissOutside)
    document.addEventListener('focusin', dismissOutside)
    window.addEventListener('keydown', onKeyDown)
    return () => {
      desktop.removeEventListener('change', close)
      document.removeEventListener('pointerdown', dismissOutside)
      document.removeEventListener('focusin', dismissOutside)
      window.removeEventListener('keydown', onKeyDown)
    }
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
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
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
              onClick={handleAnchorLink('#main-content')}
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
              {!authLoading && (
                <a
                  className={isScrolled || mobileMenuOpen ? 'gm-key-dark' : 'gm-key-light'}
                  href={isAuthenticated ? '/projects' : '/login'}
                  onClick={handleInternalLink(isAuthenticated ? '/projects' : '/login')}
                >
                  {isAuthenticated ? 'Проекты' : 'Войти'}
                </a>
              )}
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
                ref={menuButton}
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
            <div id="gm-mobile-drawer" className="gm-mobile-drawer" role="region" aria-label="Меню навигации">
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
          {/* 1. Hero — солнечная береговая обсерватория с чистым небом слева и рабочим столом справа */}
          <section ref={heroRef} className="gm-hero" aria-label="Вступление">
            <div className="gm-hero-pin">
              <motion.picture className="gm-hero-media" style={{ y: parallaxY, scale: parallaxScale }}>
                <source media="(max-width: 600px)" srcSet={mobileObservatory} />
                <img
                  src={heroObservatory}
                  alt="Обсерватория с медным куполом на берегу горного озера"
                  width={1672}
                  height={941}
                  fetchPriority="high"
                  decoding="async"
                  className="gm-hero-img"
                />
              </motion.picture>

              <div className="gm-hero-scrim" aria-hidden="true" />

              <motion.div
                className="gm-hero-stage"
                style={shouldReduceMotion ? undefined : { opacity: copyOpacity, visibility: copyVisibility }}
              >
                <div className="gm-hero-copy">
                  <motion.h1
                    className="gm-hero-title"
                    initial={shouldReduceMotion ? false : { opacity: 0.01, y: 18 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={shouldReduceMotion ? { duration: 0 } : { duration: 0.6, ease: [0.23, 1, 0.32, 1] }}
                  >
                    {HERO_COPY.title}
                  </motion.h1>
                  <motion.p
                    className="gm-hero-support"
                    initial={shouldReduceMotion ? false : { opacity: 0.01, y: 14 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={
                      shouldReduceMotion ? { duration: 0 } : { duration: 0.6, delay: 0.09, ease: [0.23, 1, 0.32, 1] }
                    }
                  >
                    {HERO_COPY.support}
                  </motion.p>
                  <motion.div
                    className="gm-hero-actions"
                    initial={shouldReduceMotion ? false : { opacity: 0.01, y: 12 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={
                      shouldReduceMotion ? { duration: 0 } : { duration: 0.55, delay: 0.18, ease: [0.23, 1, 0.32, 1] }
                    }
                  >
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
                          <ArrowRight size={15} aria-hidden="true" />
                        </a>
                        <a
                          href="#demo"
                          className="gm-key-glass"
                          onClick={handleAnchorLink('#demo')}
                        >
                          <Play size={13} fill="currentColor" aria-hidden="true" />
                          {HERO_COPY.secondaryCta}
                        </a>
                      </>
                    )}
                  </motion.div>
                </div>

                {/* Стек уведомлений над рабочим столом в правом нижнем секторе */}
                <ul className="gm-hero-notices" aria-label="Примеры статусов ИИ-наставника">
                  {HERO_NOTICES.map((notice, index) => (
                    <motion.li
                      key={notice.id}
                      className="gm-hero-notice"
                      initial={shouldReduceMotion ? false : { opacity: 0, y: 24, scale: 0.96 }}
                      animate={{ opacity: 1, y: 0, scale: 1 }}
                      transition={
                        shouldReduceMotion
                          ? { duration: 0 }
                          : {
                              type: 'spring',
                              stiffness: 190,
                              damping: 22,
                              delay: 0.58 + index * 0.63,
                            }
                      }
                    >
                      <span className={`gm-notice-icon is-${notice.tone}`} aria-hidden="true">
                        {notice.tone === 'green' ? <ShieldCheck /> : notice.tone === 'sky' ? <Target /> : <CalendarCheck />}
                      </span>
                      <span className="gm-notice-body">
                        <span className="gm-notice-title">{notice.title}</span>
                        <span className="gm-notice-meta">{notice.meta}</span>
                      </span>
                    </motion.li>
                  ))}
                </ul>
              </motion.div>

              <motion.a
                href="#demo"
                className="gm-hero-pill"
                style={shouldReduceMotion ? undefined : { opacity: pillOpacity, visibility: pillVisibility }}
                onClick={handleAnchorLink('#demo')}
              >
                <span className="gm-hero-pill-dot" aria-hidden="true" />
                <span>{HERO_COPY.scrollPill}</span>
                <ArrowDown size={13} aria-hidden="true" />
              </motion.a>
            </div>
          </section>

          {/* 2. Обзор рабочего пространства (#demo) */}
          <section ref={overviewRef} id="demo" className="gm-section gm-overview" aria-labelledby="gm-overview-title">
            <HeroMosaicDissolve scrollYProgress={shouldReduceMotion ? undefined : scrollYProgress} />
            <div className="gm-marketing-container">
              <motion.div
                className="gm-section-header is-centered"
                initial={shouldReduceMotion ? false : { opacity: 0, y: 18 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.2 }}
                transition={shouldReduceMotion ? { duration: 0 } : { duration: 0.55, ease: [0.23, 1, 0.32, 1] }}
              >
                <h2 id="gm-overview-title" className="gm-heading-two-tone">
                  Семь этапов PDLC в одном проекте.
                  <span className="gm-tone-faint"> Попробуйте на примере.</span>
                </h2>
                <p className="gm-section-lead">
                  Откройте раздел, задайте вопрос наставнику и проверьте его ответ по источникам. Черновик попадёт в проект, когда вы его одобрите.
                </p>
              </motion.div>

              <motion.div
                className="gm-overview-demo-wrap"
                initial={shouldReduceMotion ? false : { opacity: 0, y: 22 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.1 }}
                transition={
                  shouldReduceMotion ? { duration: 0 } : { duration: 0.62, delay: 0.08, ease: [0.23, 1, 0.32, 1] }
                }
              >
                <InteractiveWorkspaceDemo
                  activeStageId={activeStageId}
                  onActiveStageChange={setActiveStageId}
                  ctaHref={ctaPrimaryPath}
                  ctaLabel={demoCtaLabel}
                  onNavigate={handleNavigate}
                />
              </motion.div>

              <div className="gm-editorial-grid">
                {EDITORIAL_COLUMNS.map((column, index) => (
                  <motion.div
                    key={column.id}
                    className="gm-editorial-col"
                    initial={shouldReduceMotion ? false : { opacity: 0, y: 16 }}
                    whileInView={{ opacity: 1, y: 0 }}
                    viewport={{ once: true, amount: 0.25 }}
                    transition={
                      shouldReduceMotion
                        ? { duration: 0 }
                        : { duration: 0.48, delay: index * 0.08, ease: [0.23, 1, 0.32, 1] }
                    }
                  >
                    <p className="gm-editorial-text">
                      <strong className="gm-editorial-lead">{column.lead}</strong>{' '}
                      {column.body}
                    </p>
                  </motion.div>
                ))}
              </div>
            </div>
          </section>

          {/* 3. Пошаговые этапы (#stages) */}
          <section id="stages" className="gm-section gm-stories" aria-labelledby="gm-stories-title">
            <div className="gm-marketing-container">
              <motion.div
                className="gm-section-header is-centered"
                initial={shouldReduceMotion ? false : { opacity: 0, y: 18 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.2 }}
                transition={shouldReduceMotion ? { duration: 0 } : { duration: 0.55, ease: [0.23, 1, 0.32, 1] }}
              >
                <h2 id="gm-stories-title" className="gm-heading-two-tone">
                  От гипотезы до запуска.
                  <span className="gm-tone-faint"> Три шага команды.</span>
                </h2>
                <p className="gm-section-lead">
                  Откройте этап, чтобы увидеть, как команда проверяет идею, выбирает функции и планирует работу.
                </p>
              </motion.div>
            </div>

            <motion.div
              className="gm-stories-wrap"
              initial={shouldReduceMotion ? false : { opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.12 }}
              transition={shouldReduceMotion ? { duration: 0 } : { duration: 0.6, ease: [0.23, 1, 0.32, 1] }}
            >
              <StoryAccordion onSelectStage={handleSelectStoryStage} />
            </motion.div>
          </section>

          {/* 4. Асимметричная секция возможностей (#features) */}
          <section id="features" className="gm-section gm-bento" aria-label="Возможности платформы">
            <motion.div
              className="gm-marketing-container"
              initial={shouldReduceMotion ? false : { opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, amount: 0.02 }}
              transition={shouldReduceMotion ? { duration: 0 } : { duration: 0.6, ease: [0.23, 1, 0.32, 1] }}
            >
              <div className="gm-section-header is-centered gm-features-intro">
                <h2 className="gm-heading-two-tone">
                  От слов пользователя <span className="gm-tone-faint">к задачам команды.</span>
                </h2>
                <p className="gm-section-lead">Выберите источник, измените доступное время или примите черновик в примере.</p>
              </div>
              <BentoSection />
            </motion.div>
          </section>

          {/* 5. Матрица находок PDLC */}
          <section className="gm-section gm-discovery-section" aria-labelledby="gm-discovery-title">
            <div className="gm-marketing-container">
              <motion.div
                className="gm-section-header is-centered"
                initial={shouldReduceMotion ? false : { opacity: 0, y: 18 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.25 }}
                transition={shouldReduceMotion ? { duration: 0 } : { duration: 0.55, ease: [0.23, 1, 0.32, 1] }}
              >
                <h2 id="gm-discovery-title" className="gm-heading-small-two-tone">
                  Словарь команды.
                  <span className="gm-tone-faint"> Выберите термин, чтобы узнать больше.</span>
                </h2>
              </motion.div>

              <DiscoveryWordGrid />
            </div>
          </section>

          {/* 6. Компактный FAQ на семантических <details> */}
          <section id="faq" className="gm-section gm-faq-section" aria-labelledby="gm-faq-title">
            <div className="gm-faq-container">
              <motion.div
                className="gm-section-header is-centered"
                initial={shouldReduceMotion ? false : { opacity: 0, y: 18 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.25 }}
                transition={shouldReduceMotion ? { duration: 0 } : { duration: 0.55, ease: [0.23, 1, 0.32, 1] }}
              >
                <h2 id="gm-faq-title" className="gm-heading-small-two-tone">
                  Частые вопросы.
                  <span className="gm-tone-faint"> Коротко о данных и работе ИИ.</span>
                </h2>
              </motion.div>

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
                      {item.answer.split('\n').map(line => <p key={line}>{line}</p>)}
                    </div>
                  </details>
                ))}
              </div>
            </div>
          </section>
        </main>

        {/* 7. Завершающая сцена и компактный футер */}
        <footer className="gm-footer">
          <div className="gm-marketing-container gm-footer-intro">
            <h2 className="gm-heading-two-tone gm-footer-title">
              От первого интервью <span className="gm-tone-faint">до плана спринта.</span>
            </h2>
            <a href={ctaPrimaryPath} className="gm-key-dark" onClick={handleInternalLink(ctaPrimaryPath)}>
              {isAuthenticated ? 'Открыть кабинет' : 'Создать проект'}
              <ArrowRight size={15} aria-hidden="true" />
            </a>
          </div>
          <div ref={closingCardRef} className="gm-closing-card">
            <motion.img
              src={closingLighthouse}
              alt="Маяк над морем и парусник у зелёного мыса"
              width={2172}
              height={724}
              loading="lazy"
              decoding="async"
              style={{ y: closingImgY }}
              className="gm-closing-card-img"
            />
            <motion.div
              className="gm-closing-clouds"
              aria-hidden="true"
              style={shouldReduceMotion ? undefined : { x: cloudsX }}
            />
            <div className="gm-closing-edge" aria-hidden="true">
              <HeroMosaicDissolve />
            </div>
            <div className="gm-marketing-container gm-footer-layout">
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
          </div>
          <FooterGrassFringe />
        </footer>
      </div>
    </MotionConfig>
  )
}
