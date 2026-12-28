interface InstallPrompt extends Event {
  prompt(): Promise<void>
  userChoice: Promise<{outcome:'accepted'|'dismissed'}>
}
let pending: InstallPrompt | undefined
window.addEventListener('beforeinstallprompt', event => {
  event.preventDefault()
  pending=event as InstallPrompt
  window.dispatchEvent(new Event('gm-install-ready'))
})
export function canInstall() { return Boolean(pending) }
export async function installApp() {
  const request=pending
  if(!request) return
  pending=undefined
  window.dispatchEvent(new Event('gm-install-ready'))
  await request.prompt()
  return (await request.userChoice).outcome
}
