import { useLayoutEffect, useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { ArrowDown, ArrowUp, Check, ChevronDown, Search, Settings2, Star, X } from 'lucide-react'
import type { Destination } from './navigation'
import { Favorite, type NavigationState } from './NavigationContext'

function Order({ nav, list, items }: {
  nav: NavigationState; list: 'quick' | 'favorites'; items: Destination[]
}) {
  if (!items.length) return null
  return <section className="gm-order">
    <h3>{list === 'quick' ? 'Порядок кнопок' : 'Порядок избранного'}</h3>
    {items.map((item, index) => <div key={item.key}>
      <span>{item.label}</span>
      {([-1, 1] as const).map(move => <button key={move} type="button"
        aria-label={(move < 0 ? 'Выше · ' : 'Ниже · ') + item.label}
        disabled={!items[index + move]} onClick={() => nav.update({ list, key: item.key, move, neighbor: items[index + move].key })}>
        {move < 0 ? <ArrowUp /> : <ArrowDown />}
      </button>)}
      <button aria-label={'Убрать · ' + item.label} onClick={() => nav.update({ list, key: item.key })}><X /></button>
    </div>)}
  </section>
}

function Settings({ nav }: { nav: NavigationState }) {
  const max = nav.mobile ? 3 : 6
  return <div className="gm-settings">
    <h3>Быстрый доступ · {nav.mobile ? 'телефон' : 'компьютер'}</h3>
    <p>Выберите до {max} разделов. Звезда добавляет раздел в избранное для обоих режимов.</p>
    {nav.choices.map(item => {
      const active = nav.layout.quick.includes(item.key)
      return <div className="gm-choice" key={item.key}>
        <button aria-pressed={active} disabled={!active && nav.quick.length >= max}
          onClick={() => nav.update({ list: 'quick', key: item.key })}>
          <span>{active && <Check />}</span>{item.label}
        </button>
        <Favorite id={item.key} label={item.label} />
      </div>
    })}
    <Order nav={nav} list="quick" items={nav.quick} />
    {nav.mobile && nav.favorites.length > 0 && <button className="gm-mobile-group"
      aria-expanded={!nav.layout.collapsed.includes('favorites')}
      onClick={() => nav.update({ list: 'collapsed', key: 'favorites' })}>
      {nav.layout.collapsed.includes('favorites') ? 'Показывать избранное в меню' : 'Свернуть избранное в меню'}
    </button>}
    <Order nav={nav} list="favorites" items={nav.favorites} />
    {nav.temporary ? <p role="alert">Меню не синхронизировано. До сохранения не закрывайте страницу. <button onClick={() => nav.update()}>Повторить</button></p> :
      <p>Меню синхронизируется с аккаунтом. Для телефона и компьютера можно выбрать разные разделы.</p>}
  </div>
}

function commandGroups(nav: NavigationState, text: string) {
  const query = text.trim().toLocaleLowerCase('ru')
  const sources: [string, Destination[]][] = [
    ['Избранное', nav.mobile && !query && nav.layout.collapsed.includes('favorites') ? [] : nav.favorites],
    ['Разделы', nav.sections],
    ['Проекты', nav.rows.filter(r => r.key.startsWith('project:'))],
    ['Чаты', nav.rows.filter(r => r.key.startsWith('chat:'))],
    ['Инструменты', nav.rows.filter(r => r.key.startsWith('tool:'))],
  ]
  const seen = new Set<string>()
  return sources.flatMap(([label, rows]) => {
    const items = rows.filter(row => {
      if (seen.has(row.key) || !row.label.toLocaleLowerCase('ru').includes(query)) return false
      seen.add(row.key)
      return true
    })
    return items.length ? [{ label, items }] : []
  })
}

function Commands({ nav }: { nav: NavigationState }) {
  const [query, setQuery] = useState('')
  const [index, setIndex] = useState(0)
  const groups = commandGroups(nav, query)
  const all = groups.flatMap(group => group.items)
  const active = all[index] ?? all[0]
  const positions = new Map(all.map((row, i) => [row.key, i]))
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => { input.current?.focus() }, [])
  useEffect(() => {
    document.getElementById('cmd-' + active?.key)?.scrollIntoView({ block: 'nearest' })
  }, [active?.key])
  function onKey(event: KeyboardEvent<HTMLInputElement>) {
    if (!active || event.nativeEvent.isComposing) return
    if (event.key === 'Enter') event.preventDefault()
    const keys: Record<string, number> = {
      Home: 0, End: all.length - 1, ArrowDown: (index + 1) % all.length,
      ArrowUp: (index + all.length - 1) % all.length,
    }
    if (event.key === 'Enter') nav.go(active.href)
    if (!Object.hasOwn(keys, event.key)) return
    event.preventDefault()
    setIndex(keys[event.key])
  }
  return <>
    <label className="gm-find"><Search />
      <input ref={input} value={query} aria-label="Поиск команд" role="combobox"
        aria-expanded="true" aria-controls="gm-commands" autoComplete="off"
        aria-activedescendant={active && 'cmd-' + active.key} placeholder="Раздел, проект, инструмент или чат"
        onChange={e => { setQuery(e.target.value); setIndex(0) }} onKeyDown={onKey} />
    </label>
    <div className="gm-results" id="gm-commands" role="listbox" aria-label="Команды">
      {groups.map(group => <section key={group.label} role="group" aria-label={group.label}>
        <h3 role="presentation">{group.label}</h3>
        {group.items.map(item => <button key={item.key} role="option" tabIndex={-1}
          id={'cmd-' + item.key} aria-selected={item === active}
          onPointerMove={e => { if (e.pointerType === 'mouse' && (e.movementX || e.movementY)) setIndex(positions.get(item.key) ?? 0) }}
          onClick={() => nav.go(item.href)}>
          <span>{item.label}</span>{nav.settings.favorites.includes(item.key) && <Star size={15} />}
        </button>)}
      </section>)}
    </div>
    {!active && <p role="status">Ничего не найдено</p>}
    {active && <div className="gm-selected">
      <Favorite id={active.key} label={active.label} />
      <span>{active.label}</span>
      <button onClick={() => nav.go(active.href)}>Открыть</button>
    </div>}
  </>
}

export function NavigationDialog({ nav }: { nav: NavigationState }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const settings = nav.view === 'settings'
  useLayoutEffect(() => {
    const node = dialog.current!
    const trigger = document.activeElement
    node.showModal()
    node.querySelector('input')?.focus()
    return () => {
      node.close()
      const target = trigger instanceof HTMLElement && trigger.isConnected && trigger.getClientRects().length
        ? trigger : document.querySelector<HTMLElement>('.workspace-mobile-nav-trigger')
      target?.focus({ preventScroll: true })
    }
  }, [])
  return <dialog ref={dialog} className="gm-navigation" aria-labelledby="gm-nav-title"
    onCancel={() => nav.setView(null)} onClick={e => { if (e.target === e.currentTarget) nav.setView(null) }}>
    <div className="gm-dialog-body">
      <header>
        <h2 id="gm-nav-title">{settings ? 'Настроить меню' : 'Быстрые команды'}</h2>
        <button onClick={() => nav.setView(settings ? 'commands' : 'settings')}
          aria-label={settings ? 'Вернуться к командам' : 'Настроить меню'}>
          {settings ? <ChevronDown /> : <Settings2 />}
        </button>
        <button aria-label="Закрыть" onClick={() => nav.setView(null)}><X /></button>
      </header>
      {nav.failed && <p role="alert">Часть данных недоступна. <button onClick={nav.refresh}>Повторить</button></p>}
      {settings ? <Settings nav={nav} /> : <Commands nav={nav} />}
    </div>
  </dialog>
}
