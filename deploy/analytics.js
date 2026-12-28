// Этот файл работает только на отдельном источнике без доступа к приложению.
const site = 'https://gupka-mentor-ai.denislopuhov.ru'
const counter = 116157583
const stream = 'G-BRH1H4JJXR'
const paths = new Set(['/', '/faq', '/register', '/login', '/dashboard', '/projects',
  '/projects/new', '/projects/workspace', '/projects/onboarding', '/chat'])
const goals = new Set(['sign_up', 'project_created', 'mentor_reply'])
let page = ''

function load(src) {
  const script = document.createElement('script')
  script.async = true
  script.src = src
  document.head.append(script)
}

function gtag() { window.dataLayer.push(arguments) }
function init(url) {
  window.dataLayer = []
  window.gtag = gtag
  gtag('consent', 'default', { analytics_storage: 'granted', ad_storage: 'denied',
    ad_user_data: 'denied', ad_personalization: 'denied' })
  gtag('js', new Date())
  gtag('config', stream, { send_page_view: false, page_location: url, page_referrer: '',
    cookie_domain: 'none', allow_google_signals: false, allow_ad_personalization_signals: false })
  window.ym = function () { window.ym.a.push(arguments) }
  window.ym.a = []
  window.ym.l = Date.now()
  window.ym(counter, 'init', { defer: true, url, referrer: '', clickmap: false,
    webvisor: false, trackLinks: false, accurateTrackBounce: true })
  load('https://mc.yandex.ru/metrika/tag.js?id=' + counter)
  load('https://www.googletagmanager.com/gtag/js?id=' + stream)
}

addEventListener('message', ({ origin, source, data }) => {
  if (origin !== site || source !== parent) return
  if (paths.has(data)) {
    const url = site + data
    if (!page) init(url)
    gtag('event', 'page_view', { page_location: url, page_referrer: page, page_title: 'GupkaMentor' })
    window.ym(counter, 'hit', url, { referer: page, title: 'GupkaMentor' })
    page = url
  } else if (page && goals.has(data)) {
    gtag('event', data, { page_location: page, page_title: 'GupkaMentor' })
    window.ym(counter, 'reachGoal', data)
  }
})
