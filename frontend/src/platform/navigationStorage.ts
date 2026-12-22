import { changeNavigation, normalizeNavigation, type Change, type Navigation, type Surface } from './navigation'

// До B4 сохраняются только идентификаторы. Чтение и изменение атомарны между вкладками.
export function readNavigation(userId: string, surface: Surface, change?: Change): Promise<Navigation> {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open('gm-navigation', 1)
    open.onupgradeneeded = () => open.result.createObjectStore('accounts')
    open.onerror = () => reject(open.error)
    open.onblocked = () => reject(new Error('Хранилище занято другой вкладкой.'))
    open.onsuccess = () => {
      const db = open.result
      const transaction = db.transaction('accounts', change ? 'readwrite' : 'readonly')
      const store = transaction.objectStore('accounts')
      const request = store.get(userId)
      let next: Navigation
      request.onsuccess = () => {
        const previous = normalizeNavigation(request.result)
        next = change ? changeNavigation(previous, surface, change) : previous
        if (change) store.put(next, userId)
      }
      transaction.oncomplete = () => resolve(next)
      transaction.onabort = () => reject(transaction.error)
      db.close()
    }
  })
}
