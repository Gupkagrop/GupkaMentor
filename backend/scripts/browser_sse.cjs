// Проверяем частичный ответ до разрешения завершить генерацию.
const assert = require('node:assert/strict')
const { chromium } = require('playwright-core')
const [, , port, email, password, scheme] = process.argv
const base = scheme + '://127.0.0.1:' + port

async function run() {
  const browser = await chromium.launch({ channel: 'chrome' })
  try {
    const page = await browser.newPage({ ignoreHTTPSErrors: scheme === 'https', viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })
    page.setDefaultTimeout(9000)
    const errors = []
    const ids = []
    page.on('pageerror', err => errors.push(err.name))
    page.on('request', req => {
      if (/\/(first-message|messages)(\/stream)?$/.test(req.url()) && req.method() === 'POST') {
        ids.push(req.postDataJSON().client_message_id)
      }
    })
    await page.goto(base + '/projects/guest-check')
    await page.locator('input[type="password"]').first().waitFor()
    assert.equal(new URL(page.url()).pathname, '/login')
    const response = await page.request.post(base + '/api/v1/auth/login', { data: { email, password } })
    assert.equal(response.status(), 200)
    await page.addInitScript(token => localStorage.setItem('gupkamentor.auth.token.v1', token), (await response.json()).access_token)
    await page.context().addCookies([{ name: 'gm_cookie_notice', value: '1', url: base }])
    await page.goto(base + '/chat')
    if (scheme === 'https') {
      assert.equal(await page.evaluate(() => performance.getEntriesByType('navigation')[0].nextHopProtocol), 'h2')
    }
    const field = page.locator('.chat-composer textarea')
    const button = page.locator('.chat-send-btn')
    await field.fill('Проверка потока')
    await button.click()
    await page.getByText(/^Повтор через/).waitFor()
    assert.equal(await button.isDisabled(), true)
    assert.equal(await field.inputValue(), 'Проверка потока')
    await page.getByRole('button', { name: 'Отправить', exact: true }).waitFor()
    assert.equal(ids.length, 1)
    await button.click()
    await page.locator('.chat-partial').getByText('Начало', { exact: true }).waitFor()
    assert.ok(await page.locator('.chat-live-status').isVisible())
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false)
    assert.equal((await page.request.post(base + '/api/v1/test-release')).ok(), true)
    const answer = page.locator('.chat-msg--assistant').getByText('Начало ответа', { exact: true })
    await answer.waitFor()
    await page.waitForURL(/\/chat\/.+/)
    await page.reload()
    await answer.waitFor()
    assert.equal(await page.locator('.chat-msg--assistant').count(), 1)
    assert.ok(ids[0])
    assert.deepEqual(ids, [ids[0], ids[0]])
    await field.fill('Остановить генерацию')
    await button.click()
    await page.locator('.chat-partial').waitFor()
    await page.getByRole('button', { name: 'Остановить', exact: true }).click()
    await page.locator('.chat-partial').waitFor({ state: 'detached' })
    assert.equal(await field.inputValue(), 'Остановить генерацию')
    await page.reload()
    await answer.waitFor()
    assert.equal(await page.locator('.chat-msg--assistant').count(), 1)
    await page.goto(base + '/admin')
    await page.getByRole('button', { name: 'Система', exact: true }).click()
    await page.locator('.admin-storage').getByText('Мониторинг не настроен').waitFor()
    assert.equal(await page.locator('.admin-storage').evaluate(el => el.scrollWidth > el.clientWidth), false)
    assert.deepEqual(errors, [])
    console.log('SSE OK')
  } finally {
    await browser.close()
  }
}
run().catch(error => { console.error(error); process.exitCode = 1 })
