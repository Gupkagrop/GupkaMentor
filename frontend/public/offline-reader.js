import { prefix, unseal } from './offline-vault.js'

const items = document.querySelector('#items')
const status = document.querySelector('#status')
function element(tag, text, parent) {
  const node = document.createElement(tag)
  node.textContent = text
  parent.append(node)
  return node
}
function show() {
  items.replaceChildren()
  let keys
  try { keys = Object.keys(localStorage).filter(key => key.startsWith(prefix)).sort() }
  catch { status.textContent = 'Хранилище браузера недоступно.'; return }
  if (!keys.length) { element('p','На этом устройстве пока нет сохранённых копий.',items); return }
  keys.forEach((key, index) => {
    const card = element('article','',items)
    element('h2',`Зашифрованная копия ${index+1}`,card)
    const form = element('form','',card)
    const label = element('label','Пароль копии',form)
    const input = element('input','',form)
    input.type='password';input.autocomplete='off';input.required=true
    input.id='password-'+index;label.htmlFor=input.id
    const open = element('button','Открыть',form);open.type='submit'
    const error = element('p','',form);error.setAttribute('role','alert')
    const result = element('div','',card)
    form.addEventListener('submit',async event=>{
      event.preventDefault();open.disabled=true;error.textContent='';result.replaceChildren()
      try {
        const value = await unseal(JSON.parse(localStorage.getItem(key)),input.value)
        if (!value || typeof value.title !== 'string' || typeof value.content !== 'string') throw Error('format')
        element('h3',value.title,result);element('pre',value.content,result)
        input.value=''
      } catch {error.textContent='Неверный пароль или копия повреждена.'}
      finally {open.disabled=false}
    })
    const remove=element('button','Удалить копию',card);remove.type='button';remove.className='secondary'
    remove.addEventListener('click',()=>{
      if (!confirm('Удалить эту локальную копию? Материал на сервере останется.')) return
      try {localStorage.removeItem(key);status.textContent='Локальная копия удалена.';show()}
      catch {status.textContent='Не удалось удалить копию.'}
    })
  })
}
show()
