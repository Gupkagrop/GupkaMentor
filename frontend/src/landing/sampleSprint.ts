export const BACKLOG_ITEMS = [
  { title: 'Схема подписок и дат продления (SQLite)', hours: 6, owner: 'human' },
  { title: 'Форма добавления и редактирования подписки', hours: 8, owner: 'human' },
  { title: 'Планировщик уведомлений за сутки до продления', hours: 10, owner: 'human' },
  { title: 'Тексты писем и проверка формулировок без ПДн', hours: 6, owner: 'agent' },
  { title: 'Тест-кейсы на високосные даты и часовые пояса', hours: 6, owner: 'agent' },
] as const

export const plannedHours = BACKLOG_ITEMS.reduce((sum, item) => sum + item.hours, 0)
