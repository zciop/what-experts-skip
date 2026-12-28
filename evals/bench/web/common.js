let language = 'en'
const $ = id => document.getElementById(id)
const t = key => words[language][key] ?? key

function translate() {
  document.documentElement.lang = language
  for (const node of document.querySelectorAll('[data-t]')) node.textContent = t(node.dataset.t)
  for (const b of document.querySelectorAll('[data-language]')) b.setAttribute('aria-pressed', b.dataset.language === language)
}

function languages(redraw) {
  for (const b of document.querySelectorAll('[data-language]')) b.onclick = () => { language = b.dataset.language; translate(); redraw() }
}

async function send(url, options) {
  const response = await fetch(url, options && { ...options, headers: { 'Content-Type': 'application/json' } })
  const body = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : `HTTP ${response.status}`)
  return body
}
