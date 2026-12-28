/** Формирует цитату из выделения внутри сообщения или из всего текста. */
export function quoteMessage(container: Element, fallback: string): string {
  const selection = window.getSelection()
  const selected = selection && selection.rangeCount > 0 && container.contains(selection.anchorNode) && container.contains(selection.focusNode)
    ? selection.toString().trim() : ''
  return (selected || fallback).split('\n').map(line => `> ${line}`).join('\n')
}

/** Сохраняет переписку на устройстве пользователя. */
export function exportConversation(title: string, lines: Array<{ role: string; text: string }>) {
  const content = [`# ${title}`, '', ...lines.flatMap(line => [`## ${line.role}`, '', line.text, ''])].join('\n')
  const url = URL.createObjectURL(new Blob([content], { type: 'text/markdown;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = 'gupkamentor-chat.md'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** Дата разделителя в локальном часовом поясе. */
export function messageDay(value?: string): string {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString('ru-RU', { day: 'numeric', month: 'long', year: 'numeric' })
}
