// Этот файл работает только на отдельном источнике без доступа к приложению.
const site = 'https://gupka-mentor-ai.denislopuhov.ru'
const counter = 116157583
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

function init(url) {
  window.ym = function () { window.ym.a.push(arguments) }
  window.ym.a = []
  window.ym.l = Date.now()
  window.ym(counter, 'init', { defer: true, url, referrer: '', clickmap: false,
    webvisor: false, trackLinks: false, accurateTrackBounce: true })
  load('https://mc.yandex.ru/metrika/tag.js?id=' + counter)
}

addEventListener('message', ({ origin, source, data }) => {
  if (origin !== site || source !== parent) return
  if (paths.has(data)) {
    const url = site + data
    if (!page) init(url)
    window.ym(counter, 'hit', url, { referer: page, title: 'GupkaMentor' })
    page = url
  } else if (page && goals.has(data)) {
    window.ym(counter, 'reachGoal', data)
  }
})
