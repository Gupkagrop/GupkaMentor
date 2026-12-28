const encoder = new TextEncoder()
const decoder = new TextDecoder()
const iterations = 310000
export const prefix = 'gupkamentor.offline.v1.'

async function derive(password, salt) {
  const material = await crypto.subtle.importKey('raw', encoder.encode(password), 'PBKDF2', false, ['deriveKey'])
  return crypto.subtle.deriveKey({name:'PBKDF2',hash:'SHA-256',salt,iterations}, material, {name:'AES-GCM',length:256}, false, ['encrypt','decrypt'])
}

export async function seal(value, password) {
  if (typeof password !== 'string' || password.length < 12) throw new Error('Пароль должен содержать не менее 12 символов.')
  const salt = crypto.getRandomValues(new Uint8Array(16))
  const iv = crypto.getRandomValues(new Uint8Array(12))
  const key = await derive(password, salt)
  const data = await crypto.subtle.encrypt({name:'AES-GCM',iv}, key, encoder.encode(JSON.stringify(value)))
  return {version:1,salt:Array.from(salt),iv:Array.from(iv),data:Array.from(new Uint8Array(data))}
}

export async function unseal(record, password) {
  if (record?.version !== 1 || !Array.isArray(record.salt) || record.salt.length !== 16 || !Array.isArray(record.iv) || record.iv.length !== 12 || !Array.isArray(record.data) || record.data.length < 16 || record.data.length > 2000000) throw new Error('Повреждённая копия.')
  const key = await derive(password, new Uint8Array(record.salt))
  const data = await crypto.subtle.decrypt({name:'AES-GCM',iv:new Uint8Array(record.iv)}, key, new Uint8Array(record.data))
  return JSON.parse(decoder.decode(data))
}
