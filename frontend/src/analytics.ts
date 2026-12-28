const site = 'https://gupka-mentor-ai.denislopuhov.ru'
const origin = 'https://stats.gupka-mentor-ai.denislopuhov.ru'
const screens = new Map(Object.entries({
  home: '/', help: '/faq', login: '/login', register: '/register',
  dashboard: '/dashboard', projects: '/projects', 'project-new': '/projects/new',
  workspace: '/projects/workspace', onboarding: '/projects/onboarding', chat: '/chat',
}))
export const screenPath = (name: string) => screens.get(name)

export function consent(cookies: string): boolean | undefined {
  const values = cookies.split(';').map(value => value.trim())
  if (values.includes('gm_analytics=no')) return false
  return values.includes('gm_analytics=yes') ? true : undefined
}

let frame: HTMLIFrameElement | undefined
let ready = false
let queue: string[] = []
let current: string | undefined
let last: string | undefined

function stop() {
  frame?.remove()
  frame = undefined
  ready = false
  queue = []
  last = undefined
}

function allowed() {
  return location.origin === site && consent(document.cookie) === true
}

function send(value: string) {
  if (!frame || !allowed()) return
  if (ready) frame.contentWindow?.postMessage(value, origin)
  else if (queue.length < 20) queue.push(value)
}

export function trackGoal(goal: 'sign_up' | 'project_created' | 'mentor_reply') {
  if (current) send(goal)
}

export function trackScreen(name: string) {
  current = screenPath(name)
  refreshAnalytics()
}

export function refreshAnalytics() {
  if (!current || !allowed()) return stop()
  if (current === last) return
  if (!frame) {
    const element = document.createElement('iframe')
    frame = element
    element.hidden = true
    element.title = 'Статистика посещений'
    element.referrerPolicy = 'no-referrer'
    element.sandbox.add('allow-scripts', 'allow-same-origin')
    element.src = origin + '/'
    element.onload = () => {
      if (frame !== element) return
      ready = true
      queue.splice(0).forEach(send)
    }
    document.body.append(element)
  }
  last = current
  send(current)
}
