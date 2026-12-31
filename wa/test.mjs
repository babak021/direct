// node --test wa/test.mjs  (run from /opt/direct with deps installed in wa/)
import { test } from 'node:test'
import assert from 'node:assert'
process.env.NODE_ENV = 'test'
process.env.WA_SECRET = 's3cret'
const { server, wanted, statusOf, itemOf, chatJid, wantedJid, retryDelay, makeOutbox } = await import('./index.js')

test('rejects requests without secret', async () => {
  await new Promise(r => server.listen(0, r))
  const port = server.address().port
  const bad = await fetch(`http://127.0.0.1:${port}/status`)
  assert.equal(bad.status, 403)
  const ok = await fetch(`http://127.0.0.1:${port}/status`, { headers: { 'X-WA-Secret': 's3cret' } })
  assert.equal(ok.status, 200)
  server.close()
})

test('mirrors 1:1 chats incl. own messages; skips groups, status, channels', () => {
  assert.equal(wanted({ key: { remoteJid: '98912@s.whatsapp.net', fromMe: false } }), true)
  assert.equal(wanted({ key: { remoteJid: '123@g.us', fromMe: false } }), false)
  assert.equal(wanted({ key: { remoteJid: 'status@broadcast', fromMe: false } }), false)
  assert.equal(wanted({ key: { remoteJid: '98912@s.whatsapp.net', fromMe: true } }), true)
  assert.equal(wantedJid('1@newsletter'), false)
})

test('record shape: incoming text is bot-eligible only when live; own phone message never is', () => {
  const inc = { key: { id: 'A', remoteJid: '98912@s.whatsapp.net', fromMe: false }, pushName: 'علی', messageTimestamp: 1700000000, message: { conversation: 'سلام' } }
  assert.deepEqual(itemOf(inc, true), { t: 'msg', id: 'A', jid: '98912@s.whatsapp.net', mine: false, name: 'علی', kind: 'text', text: 'سلام', ts: 1700000000, status: 0, bot: true })
  assert.equal(itemOf(inc, false).bot, false)
  const own = { key: { id: 'B', remoteJid: '98912@s.whatsapp.net', fromMe: true }, pushName: 'me', status: 3, messageTimestamp: 5, message: { extendedTextMessage: { text: 'جواب' } } }
  const o = itemOf(own, true)
  assert.equal(o.mine, true); assert.equal(o.bot, false); assert.equal(o.name, ''); assert.equal(o.status, 2)
})

test('media, revoke and edit', () => {
  const k = { id: 'C', remoteJid: '1@s.whatsapp.net', fromMe: false }
  assert.equal(itemOf({ key: k, message: { audioMessage: { ptt: true } } }).kind, 'voice')
  assert.deepEqual([itemOf({ key: k, message: { imageMessage: { caption: 'x' } } }).kind, itemOf({ key: k, message: { imageMessage: { caption: 'x' } } }).text], ['image', 'x'])
  assert.equal(itemOf({ key: k, message: { senderKeyDistributionMessage: {} } }), null)
  assert.deepEqual(itemOf({ key: k, message: { protocolMessage: { type: 0, key: { id: 'Z' } } } }), { t: 'del', id: 'Z' })
  assert.deepEqual(itemOf({ key: k, message: { protocolMessage: { type: 14, key: { id: 'Z' }, editedMessage: { conversation: 'new' } } } }), { t: 'edit', id: 'Z', text: 'new' })
})

test('status ticks and LID chats', () => {
  assert.deepEqual([0, 1, 2, 3, 4, 5].map(statusOf), [0, 0, 1, 2, 3, 3])
  assert.equal(statusOf('READ'), 3)
  assert.equal(chatJid({ key: { remoteJid: '9@lid', remoteJidAlt: '98912@s.whatsapp.net' } }), '98912@s.whatsapp.net')
  assert.equal(chatJid({ key: { remoteJid: '9@lid' } }), '9@lid')
})

test('reconnect backs off, caps at 5 minutes, restarts at once after pairing', () => {
  const mid = () => 0.5
  assert.deepEqual([0, 1, 2, 3, 4, 5, 6, 7, 8, 20].map(n => retryDelay(428, n, mid)), [3000, 6000, 12000, 24000, 48000, 96000, 192000, 300000, 300000, 300000])
  assert.equal(retryDelay(515, 9, mid), 500)
  assert.ok(retryDelay(428, 0, () => 0) >= 2400 && retryDelay(428, 0, () => 0.999) <= 3600)
})

test('outbox keeps order and retries until the panel is back', async () => {
  const got = []; let up = false
  const ob = makeOutbox(async b => { if (!up) return false; got.push(b); return true })
  await ob.push(1); await ob.push(2); await ob.push(3)
  assert.equal(ob.size(), 3); assert.deepEqual(got, [])
  up = true; await ob.run()
  assert.deepEqual(got, [1, 2, 3]); assert.equal(ob.size(), 0)
})
test('outbox is bounded', async () => {
  const ob = makeOutbox(async () => false, 3)
  for (let i = 0; i < 10; i++) await ob.push(i)
  assert.equal(ob.size(), 3)
  const big = makeOutbox(async () => false, 1000, 100)   // byte cap
  for (let i = 0; i < 10; i++) await big.push('x'.repeat(40))
  assert.ok(big.size() <= 2)
})
test('overflow during a send never drops an unsent item', async () => {
  const got = []; let release
  const ob = makeOutbox(async b => { if (b === 'a') await new Promise(r => { release = r }); got.push(b); return true }, 2)
  const p = ob.push('a'); await ob.push('b'); await ob.push('c')   // trims 'a' while it is being sent
  release(); await p; await ob.run()
  assert.deepEqual(got, ['a', 'b', 'c'])
})
test('secret compare is constant-time and exact', async () => {
  const { same } = await import('./index.js')
  assert.ok(same('abc', 'abc')); assert.ok(!same('abc', 'abd')); assert.ok(!same(undefined, 'abc')); assert.ok(!same('ab', 'abc'))
})
test('a ready file becomes its own message, without any text', async () => {
  const { fileContent } = await import('./index.js')
  const b64 = Buffer.from('abc').toString('base64')
  const pdf = fileContent({ kind: 'pdf', name: 'لیست قیمت', b64 })
  assert.equal(pdf.fileName, 'لیست قیمت.pdf'); assert.equal(pdf.document.toString(), 'abc')
  const img = fileContent({ kind: 'image', mime: 'image/png', w: 10, h: 20, thumb: 'eA==', b64 })
  assert.deepEqual([img.mimetype, img.width, img.height, img.jpegThumbnail, img.caption], ['image/png', 10, 20, 'eA==', undefined])
  assert.throws(() => fileContent({ kind: 'pdf', b64: '' }))
})
