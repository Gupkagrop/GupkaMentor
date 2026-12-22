(function () {
  try {
    var match = document.cookie.match(/(?:^|;\s*)gm_theme=(dark|light)(?:;|$)/)
    var theme = match && match[1] === 'dark' ? 'dark' : 'light'
    document.documentElement.setAttribute('data-theme', theme)
    var meta = document.querySelector('meta[name="theme-color"]')
    if (meta) {
      meta.setAttribute('content', theme === 'dark' ? '#151513' : '#f5f5f2')
    }
  } catch (e) {
    document.documentElement.setAttribute('data-theme', 'light')
  }
})()
