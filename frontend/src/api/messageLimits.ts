// Считаем кодовые точки, как Pydantic. Эмодзи вне BMP занимает две единицы UTF-16.
export const MAX_MESSAGE_CHARS = 16_000
export const MESSAGE_LIMIT_NOTICE = 'До 16 000 символов. Сократите текст или приложите файл. Ввод не изменён.'

export function messageLength(text: string) {
  return Array.from(text).length
}

export function messageCounter(text: string) {
  if (text.length < MAX_MESSAGE_CHARS * 0.9) return ''
  const count = messageLength(text)
  return count >= MAX_MESSAGE_CHARS * 0.9 ? count + ' / ' + MAX_MESSAGE_CHARS : ''
}
