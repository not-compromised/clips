import { createHash } from 'node:crypto'
import { readFileSync, lstatSync } from 'node:fs'
import { createServer } from 'node:http'
import { join, resolve } from 'node:path'
import { DatabaseSync } from 'node:sqlite'
import { pathToFileURL } from 'node:url'

const assets = new Map(['index.html', 'review.css', 'review.js'].map((name, i) => [
  i ? '/' + name : '/', [readFileSync(new URL(name, import.meta.url)), ['text/html', 'text/css', 'text/javascript'][i]]
]))

function catalog(folder) {
  const media = new Map()
  const studies = JSON.parse(readFileSync(join(folder, 'reviews.json'), 'utf8')).map(study => {
    const { title, question, seconds, cuts, cues } = study
    if (!title || !question) throw Error('Each comparison needs a title and question')
    if (!Array.isArray(cuts) || cuts.length !== 2) throw Error('Expected two cuts')
    if (!Number.isFinite(seconds) || seconds <= 0 || seconds > 180) throw Error('Expected up to 180 seconds')
    if (!Array.isArray(cues) || !cues.every(c => c?.label && Number.isFinite(c.at) && c.at >= 0 && c.at < seconds))
      throw Error('Expected labelled cues within the comparison')
    const videos = cuts.map(({ file, name, revision }) => {
      if (!/^[a-z0-9_-]+\.mp4$/i.test(file) || !name || !revision) throw Error('Invalid cut')
      const path = join(folder, file)
      const info = lstatSync(path)
      if (!info.isFile() || info.size < 1 || info.size > 32 * 1024 * 1024) throw Error('Expected a small MP4 file')
      const bytes = readFileSync(path)
      const src = '/media/' + createHash('sha256').update(bytes).digest('hex')
      media.set(src, bytes)
      return { src, name, revision }
    })
    const record = { title, question, seconds, cuts: videos, cues: cues.map(({ at, label }) => ({ at, label })) }
    const id = createHash('sha256').update(JSON.stringify(record)).digest('hex').slice(0, 24)
    return { id, ...record }
  })
  if (!studies.length || new Set(studies.map(s => s.id)).size !== studies.length) throw Error('Missing or duplicate reviews')
  return { studies, media }
}

function video(req, res, bytes) {
  const range = req.headers.range
  const match = /^bytes=(\d*)-(\d*)$/.exec(range)
  if (!match || (!match[1] && !match[2])) return res.writeHead(200, { 'Content-Length': bytes.length }).end(bytes)
  const start = match[1] ? Number(match[1]) : Math.max(0, bytes.length - Number(match[2]))
  const end = match[1] && match[2] ? Math.min(bytes.length - 1, Number(match[2])) : bytes.length - 1
  if (!(start >= 0 && start <= end))
    return res.writeHead(416, { 'Content-Range': 'bytes */' + bytes.length }).end()
  res.writeHead(206, { 'Content-Range': 'bytes ' + start + '-' + end + '/' + bytes.length,
                       'Content-Length': end - start + 1 }).end(bytes.subarray(start, end + 1))
}

export function reviewServer(folder, origin, reviewers) {
  const site = new URL(origin)
  if (site.origin !== origin || !(site.protocol === 'https:' || (site.protocol === 'http:' && site.hostname === '127.0.0.1'))
      || !reviewers.size || new Set(reviewers.values()).size !== reviewers.size
      || [...reviewers].some(([id, name]) => !id || !name)) throw Error('Configure origin and unique reviewers')
  const { studies, media } = catalog(folder)
  const db = new DatabaseSync(join(folder, 'feedback.sqlite'))
  db.exec(`CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY, review TEXT, author TEXT, request TEXT, at REAL, kind TEXT, body TEXT,
    UNIQUE(review, author, request))`)
  const list = db.prepare('SELECT id, author, at, kind, body FROM notes WHERE review=? ORDER BY id DESC')
  const save = db.prepare(`INSERT INTO notes(review,author,request,at,kind,body)
    VALUES(?,?,?,?,?,?) ON CONFLICT(review,author,request) DO NOTHING`)

  const server = createServer(async (req, res) => {
    res.setHeader('Cache-Control', 'private, no-store')
    res.setHeader('Content-Security-Policy', "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'none'")
    res.setHeader('X-Content-Type-Options', 'nosniff')
    res.setHeader('Referrer-Policy', 'no-referrer')
    const fail = code => res.writeHead(code).end()
    const json = obj => res.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify(obj))
    const author = reviewers.get(req.headers['tailscale-user-login'])
    if (!author || req.headers.host !== site.host || (req.headers.origin && req.headers.origin !== site.origin)) return fail(403)
    const path = req.url.split('?', 1)[0]
    const read = req.method === 'GET' || req.method === 'HEAD'
    if (read && assets.has(path)) {
      const [bytes, mime] = assets.get(path)
      return res.writeHead(200, { 'Content-Type': mime + '; charset=utf-8' }).end(bytes)
    }
    if (read && media.has(path)) {
      res.setHeader('Content-Type', 'video/mp4')
      res.setHeader('Accept-Ranges', 'bytes')
      return video(req, res, media.get(path))
    }
    if (read && path === '/reviews') return json({ author, studies })
    const study = studies.find(s => path === '/notes/' + s.id)
    if (!study) return fail(404)
    try {
      if (!read) {
        if (req.method !== 'POST') return fail(405)
        if (req.headers.origin !== site.origin || req.headers['content-type']?.split(';', 1)[0].trim().toLowerCase() !== 'application/json') return fail(403)
        const chunks = []
        let size = 0
        for await (const chunk of req) {
          size += chunk.length
          if (size > 4096) return fail(413)
          chunks.push(chunk)
        }
        let input
        try { input = JSON.parse(Buffer.concat(chunks).toString()) } catch { return fail(400) }
        const { request, at, kind, body } = input ?? {}
        if (!Number.isFinite(at) || at < 0 || at > study.seconds || !['A','B','issue','idea'].includes(kind)
            || typeof body !== 'string' || body.length > 500 || (kind.length > 1 && !body.trim())
            || typeof request !== 'string' || !/^[a-f0-9-]{36}$/.test(request)) return fail(400)
        save.run(study.id, author, request, at, kind, body.trim())
      }
      json(list.all(study.id))
    } catch {
      fail(500)
    }
  })
  if (origin === 'http://127.0.0.1:0') server.once('listening', () => { site.port = server.address().port })
  server.on('close', () => db.close())
  return server
}

if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.umask(0o077)
  const folder = resolve(process.argv[2])
  const { origin, reviewers } = JSON.parse(readFileSync(join(folder, 'access.json'), 'utf8'))
  const server = reviewServer(folder, origin, new Map(Object.entries(reviewers)))
  const port = origin === 'http://127.0.0.1:0' ? 0 : 3968
  server.listen(port, '127.0.0.1', () => console.log(server.address().port))
}
