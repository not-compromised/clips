const $ = selector => document.querySelector(selector)
const [a, b] = document.querySelectorAll('video')
const form = $('form')
const text = $('textarea')
const play = $('#play')
const seek = $('#seek')
const save = $('#save')
const params = new URLSearchParams(location.hash.slice(1))
window.onhashchange = () => location.reload()
const labels = { A: 'Prefers A', B: 'Prefers B', issue: 'Issue', idea: 'New idea' }
let kind = 'issue'
let study, endpoint, pending, lastId = -1
let playing = false, ready = false, frame, attempt = 0

async function api(url, init) {
  const response = await fetch(url, init)
  if (!response.ok) throw Error('Review unavailable')
  return response.json()
}

function time(t) {
  const ticks = Math.round(t * 100)
  return Math.floor(ticks / 6000) + ':' + (ticks % 6000 / 100).toFixed(2).padStart(5, '0')
}

function clock() {
  seek.value = a.currentTime
  $('#clock').textContent = time(+seek.value) + ' / ' + time(study.seconds)
  $('#stamp').textContent = time(+seek.value)
}

function hold() {
  attempt++
  a.pause()
  b.pause()
}

function pause() {
  playing = false
  cancelAnimationFrame(frame)
  hold()
  play.textContent = '▶ Play both'
}

function jump(t) {
  pause()
  a.currentTime = b.currentTime = Math.min(study.seconds, Math.max(0, t))
  clock()
}

function tick() {
  if (!playing) return
  if (a.ended || b.ended || a.currentTime >= study.seconds) return jump(study.seconds)
  frame = requestAnimationFrame(tick)
  clock()
  if ([a, b].some(v => v.seeking || v.readyState < v.HAVE_FUTURE_DATA)) {
    if (!a.paused || !b.paused) hold()
    return
  }
  if (Math.abs(a.currentTime - b.currentTime) > .09) {
    hold()
    b.currentTime = a.currentTime
    return
  }
  if (!a.paused && !b.paused) return
  const run = ++attempt
  Promise.all([a.play(), b.play()]).catch(() => {
    if (run !== attempt) return
    pause()
    $('#problem').textContent = 'Could not play both cuts. Check the media and retry.'
  })
}

for (const video of [a, b]) {
  video.onwaiting = video.onseeking = () => {
    if (playing) hold()
  }
}

play.onclick = () => {
  if (playing) return pause()
  if (a.ended || b.ended || a.currentTime >= study.seconds - .02) jump(0)
  if ($('#problem').textContent.startsWith('Could not play')) $('#problem').textContent = ''
  playing = true
  play.textContent = 'Ⅱ Pause'
  tick()
}
seek.oninput = () => jump(+seek.value)
$('#share').onclick = async () => {
  const url = new URL(location.href)
  url.hash = new URLSearchParams({ review: study.id, t: seek.value })
  try {
    await navigator.clipboard.writeText(url.href)
    $('#share').textContent = 'Link copied'
    setTimeout(() => $('#share').textContent = 'Copy moment link', 1800)
  } catch {
    prompt('Copy this moment link', url.href)
  }
}

function moment(at, label, detail) {
  const button = document.createElement('button')
  const stamp = document.createElement('span')
  stamp.className = 'time'
  stamp.textContent = time(at)
  const body = document.createElement('span')
  if (detail) {
    const by = document.createElement('strong')
    by.textContent = detail
    body.append(by)
  }
  body.append(label)
  button.append(stamp, body)
  button.onclick = () => {
    if (!ready) return
    jump(at)
    if (a.getBoundingClientRect().top < 0) $('section').scrollIntoView()
  }
  return button
}

function showNotes(notes) {
  const id = notes[0]?.id ?? 0
  if (lastId >= id) return
  lastId = id
  const empty = document.createElement('small')
  empty.textContent = 'No notes yet. Pick a moment to start.'
  $('#notes').replaceChildren(...(notes.length ? notes.map(n =>
    moment(n.at, n.body, n.author + ' · ' + labels[n.kind])) : [empty]))
}

async function refresh() {
  try {
    showNotes(await api(endpoint))
    $('#notes').removeAttribute('aria-busy')
    $('#notice').textContent = ''
  } catch {
    $('#notes').setAttribute('aria-busy', 'true')
    $('#notice').textContent = 'Could not refresh shared notes. Retrying…'
  }
}

text.onfocus = pause
for (const button of document.querySelectorAll('[data-kind]')) {
  button.onclick = () => {
    pause()
    kind = button.dataset.kind
    for (const option of button.parentNode.children) option.setAttribute('aria-pressed', option === button)
    text.required = kind.length > 1
    text.placeholder = text.required ? 'What did you notice here?' : 'Why this cut? (optional)'
  }
}

form.onsubmit = async event => {
  event.preventDefault()
  pause()
  if (!ready || save.disabled) return
  const body = text.value.trim()
  if (text.required && !body) return text.focus()
  const at = +seek.value
  if (pending?.body !== body || pending.kind !== kind || pending.at !== at)
    pending = { body, at, kind, request: crypto.randomUUID() }
  save.disabled = true
  text.disabled = true
  try {
    showNotes(await api(endpoint, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pending) }))
    text.value = ''
    pending = null
    $('#problem').textContent = ''
  } catch {
    $('#problem').textContent = 'Could not confirm the note. Retry to check or save it.'
  } finally {
    save.disabled = !ready
    text.disabled = false
  }
}

async function init() {
  const { author, studies } = await api('/reviews')
  study = params.has('review') ? studies.find(s => s.id === params.get('review')) : studies[0]
  if (!study) {
    $('#title').textContent = 'This comparison is unavailable'
    $('#share').hidden = true
    const link = document.createElement('a')
    link.href = '/'
    link.textContent = 'Open current comparisons'
    $('#problem').append(link)
    return
  }
  endpoint = '/notes/' + study.id
  $('#share').disabled = true
  $('#title').textContent = study.title
  $('#viewer').textContent = author
  $('#question').textContent = study.question
  $('#source').textContent = 'Muted comparison · Same timeline · ' + study.seconds + ' seconds'
  const menu = $('#library')
  for (const s of studies) menu.add(new Option(s.title, s.id, false, s.id === study.id))
  menu.hidden = studies.length < 2
  menu.onchange = () => {
    location.hash = 'review=' + menu.value
  }
  $('#cues').replaceChildren(...study.cues.map(c => moment(c.at, c.label)))
  seek.max = study.seconds
  $('.workspace').hidden = false
  refresh()
  setInterval(refresh, 6000)
  for (const [i, video] of [a, b].entries()) {
    const cut = study.cuts[i]
    video.parentNode.querySelector('strong').textContent = cut.name
    video.parentNode.querySelector('small').textContent = cut.revision
    video.setAttribute('aria-label', cut.name)
    video.onerror = () => {
      pause()
      ready = false
      $('#share').disabled = save.disabled = seek.disabled = play.disabled = true
      $('#problem').textContent = 'One cut could not load. Check the videos before comparing.'
    }
    video.onloadedmetadata = () => {
      if (![a, b].every(v => v.readyState >= 1 && !v.error)) return
      if ([a, b].some(v => Math.abs(v.duration - study.seconds) > .1)) return video.onerror()
      ready = true
      $('#share').disabled = save.disabled = seek.disabled = play.disabled = false
      jump(Number(params.get('t')) || 0)
    }
    video.src = cut.src
  }
}

init().catch(() => {
  $('#share').hidden = true
  $('#title').textContent = 'Review unavailable'
  $('#problem').textContent = 'Check your private connection and access, then reload.'
})
