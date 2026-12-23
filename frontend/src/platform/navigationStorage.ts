import { normalizeNavigation, type Navigation } from './navigation'

// Перенос старых настроек только до первой серверной ревизии.
export function readNavigation(userId: string): Promise<Navigation | null> {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open('gm-navigation', 1)
    open.onupgradeneeded = () => open.result.createObjectStore('accounts')
    open.onerror = () => reject(open.error)
    open.onblocked = () => reject(new Error('Хранилище занято другой вкладкой.'))
    open.onsuccess = () => {
      const db = open.result
      const transaction = db.transaction('accounts', 'readonly')
      const store = transaction.objectStore('accounts')
      const request = store.get(userId)
      transaction.oncomplete = () => resolve(request.result ? normalizeNavigation(request.result) : null)
      transaction.onabort = () => reject(transaction.error)
      db.close()
    }
  })
}
