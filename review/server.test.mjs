import { request } from 'node:http'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, writeFileSync, rmSync, copyFileSync, symlinkSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { once } from 'node:events'
import { randomUUID } from 'node:crypto'
import { reviewServer } from './server.mjs'

const origin = 'https://review.invalid'
const users = new Map([['user-a', 'Alice'], ['user-b', 'Bob']])
function fixture(t) {
  const folder = mkdtempSync(join(tmpdir(), 'cuts-'))
  t.after(() => rmSync(folder, { recursive: true }))
  copyFileSync(new URL('./example.json', import.meta.url), join(folder, 'reviews.json'))
  for (const file of ['previous', 'original', 'gameplay']) writeFileSync(join(folder, file + '.mp4'), file)
  return folder
}

async function start(t, folder) {
  const server = reviewServer(folder, origin, users).listen(0, '127.0.0.1')
  await once(server, 'listening')
  t.after(() => { if (server.listening) server.close() })
  const send = (path, headers = {}, body) => new Promise((resolve, reject) => {
    const req = request({ host: '127.0.0.1', port: server.address().port, path, method: body ? 'POST' : 'GET',
      headers: { host: 'review.invalid', origin, 'tailscale-user-login': 'user-a',
        'content-type': 'application/json', ...headers } }, async response => {
      let contents = ''
      for await (const chunk of response) contents += chunk
      resolve({ status: response.statusCode, contents, json: () => JSON.parse(contents) })
    })
    req.on('error', reject)
    req.end(body)
  })
  const { studies } = (await send('/reviews')).json()
  return { server, send, studies, path: '/notes/' + studies[0].id }
}

test('only configured reviewers can see frames, labels and notes or post same-origin feedback', async t => {
  const { send, studies, path } = await start(t, fixture(t))
  const src = studies[0].cuts[0].src
  for (const url of ['/', '/reviews', src, path]) {
    for (const headers of [{ 'tailscale-user-login': '' }, { 'tailscale-user-login': 'unknown' }, { host: 'wrong.invalid' }])
      assert.equal((await send(url, headers)).status, 403)
  }
  assert.equal((await send(src, { range: 'bytes=1-3' })).contents, 'rig')
  assert.equal((await send(src, { range: 'bytes=-2' })).contents, 'al')
  assert.equal((await send(src, { range: 'bytes=18-' })).status, 416)
  assert.equal((await send('/feedback.sqlite')).status, 404)
  for (const headers of [{ origin: '' }, { origin: 'https://other.invalid' }, { 'content-type': 'text/plain' }])
    assert.equal((await send(path, headers, '{}')).status, 403)
  for (const body of ['{', '{}', 'null', ...[{ at: 9 }, { at: -1 }, { kind: 'merge' }, { body: ' ' }]
    .map(change => JSON.stringify({ request: randomUUID(), at: 1, kind: 'issue', body: 'test', ...change }))])
    assert.equal((await send(path, {}, body)).status, 400)
  assert.equal((await send(path, {}, 'a'.repeat(4097))).status, 413)
  assert.deepEqual((await send(path)).json(), [])
})

test('two reviewers share moments across restarts, retries and changed cuts', async t => {
  const folder = fixture(t)
  const { server, send, path, studies } = await start(t, folder)
  const post = JSON.stringify({ request: randomUUID(), at: 4.8, kind: 'idea', body: 'Stay wide', author: 'Bob' })
  await Promise.all([send(path, {}, post), send(path, {}, post)])
  const bob = { 'tailscale-user-login': 'user-b' }
  assert.deepEqual((await send(path, bob)).json(), [{ id: 1, author: 'Alice', at: 4.8, kind: 'idea', body: 'Stay wide' }])
  assert.equal((await send(path, bob, post)).json().length, 2)
  assert.deepEqual((await send('/notes/' + studies[1].id)).json(), [])
  await new Promise(done => server.close(done))
  const next = await start(t, folder)
  assert.equal((await next.send(path)).json().length, 2)
  writeFileSync(join(folder, 'gameplay.mp4'), 'new experiment')
  const updated = await start(t, folder)
  assert.notEqual(updated.path, path)
  assert.equal((await updated.send(path)).status, 404)
  assert.deepEqual((await updated.send(updated.path)).json(), [])
})

test('an accidental link to another file is never served', t => {
  const folder = fixture(t)
  rmSync(join(folder, 'gameplay.mp4'))
  symlinkSync('reviews.json', join(folder, 'gameplay.mp4'))
  assert.throws(() => reviewServer(folder, origin, users), /MP4/)
})

test('query strings, ordinary JSON charset and unsupported ranges work with a shared link', async t => {
  const { send, path, studies } = await start(t, fixture(t))
  const src = studies[0].cuts[0].src
  const note = JSON.stringify({ request: randomUUID(), at: 0, kind: 'A', body: '' })
  assert.deepEqual([
    (await send('/?ref=clip')).status,
    (await send(src, {range: 'items=0-1'})).status,
    (await send(src, {range: 'bytes=0-1,4-5'})).status,
    (await send(path, {'content-type': 'application/json; charset=utf-8'}, note)).status
  ], [200, 200, 200, 200])
})

test('invalid review entries name the missing fields', t => {
  const folder = fixture(t)
  writeFileSync(join(folder, 'reviews.json'), JSON.stringify([{title: 'Test', question: 'What?', seconds: 8}]))
  assert.throws(() => reviewServer(folder, origin, users), /two cuts/)
})
