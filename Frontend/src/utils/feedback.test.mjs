// Test logic phieu danh gia 👍/👎 (B59). Chay: node --test src/utils/feedback.test.mjs (tu Frontend/)
// Gia fetch — khong goi mang that, khong can backend.
import test from 'node:test'
import assert from 'node:assert/strict'
import * as F from './feedback.js'

function boNho(init = {}) {
  const m = new Map(Object.entries(init))
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), m }
}

// Gia fetch: ghi lai moi lan goi, tra status cho truoc (hoac nem loi / treo)
function giaFetch(hanhVi) {
  const goi = []
  const fn = (url, init) => {
    goi.push({ url, init, body: init?.body ? JSON.parse(init.body) : null })
    if (hanhVi === 'mang') return Promise.reject(new TypeError('Failed to fetch'))
    if (hanhVi === 'treo') return new Promise(() => {})
    if (hanhVi === 'abort') return Promise.reject(Object.assign(new Error('aborted'), { name: 'AbortError' }))
    const st = Number(hanhVi)
    return Promise.resolve({ status: st, ok: st >= 200 && st < 300, json: async () => ({}) })
  }
  fn.goi = goi
  return fn
}

const A = { userId: 'chu-sp', requestId: 'req-1', vote: 'up', lyDo: null }

test('danh tinh: mac dinh chu-sp, ghi de qua SUN_USER_ID, gia tri hong -> mac dinh', () => {
  assert.equal(F.DEFAULT_USER_ID, 'chu-sp')
  assert.equal(F.USER_ID_KEY, 'SUN_USER_ID')
  assert.equal(F.getUserId(boNho()), 'chu-sp')
  assert.equal(F.getUserId(boNho({ SUN_USER_ID: 'a@x.vn' })), 'a@x.vn')
  assert.equal(F.getUserId(boNho({ SUN_USER_ID: '  b@x  ' })), 'b@x')
  assert.equal(F.getUserId(boNho({ SUN_USER_ID: '' })), 'chu-sp')
  assert.equal(F.getUserId(boNho({ SUN_USER_ID: '   ' })), 'chu-sp')
  assert.equal(F.getUserId(boNho({ SUN_USER_ID: 'x'.repeat(101) })), 'chu-sp')
  assert.equal(F.getUserId(boNho({ SUN_USER_ID: 'x'.repeat(100) })), 'x'.repeat(100))
  assert.equal(F.getUserId(boNho({ SUN_USER_ID: 'a\nb' })), 'chu-sp')
  assert.equal(F.getUserId(null), 'chu-sp')
  assert.equal(F.getUserId(undefined), 'chu-sp')
  assert.equal(F.getUserId({}), 'chu-sp')
  const hong = { getItem: () => { throw new Error('SecurityError') } }
  assert.equal(F.getUserId(hong), 'chu-sp')
  // khong co ham hoi nguoi dung (H14: khong hoi)
  assert.equal(F.getOrAskUserId, undefined)
})

test('request_id: co/khong/rong/la -> chi gan cho tin AI CUOI cua luot', () => {
  const luot = [
    { sender: 'ai', type: 'text', text: 'Lay 3 dong' },
    { sender: 'ai', type: 'table', rows: [{ a: 1 }] },
  ]
  const g = F.attachRequestId(luot, 'R1')
  assert.equal(g[0].requestId, undefined)
  assert.equal(g[1].requestId, 'R1')
  assert.equal(g.filter((m) => m.requestId).length, 1)
  assert.equal(luot[1].requestId, undefined, 'khong sua mang goc')
  // mot tin
  assert.equal(F.attachRequestId([{ sender: 'ai', text: 'x' }], 'R2')[0].requestId, 'R2')
  // khong co / rong / khoang trang / khong phai chuoi / qua 40 ky tu -> khong gan
  for (const rid of [undefined, null, '', '   ', 123, {}, 'r'.repeat(41), 'a\nb']) {
    const k = F.attachRequestId(luot, rid)
    assert.ok(k.every((m) => !m.requestId), 'rid=' + JSON.stringify(rid))
  }
  assert.equal(F.attachRequestId(luot, ' R3 ')[1].requestId, 'R3')
  assert.equal(F.attachRequestId([{ sender: 'ai' }], 'r'.repeat(40))[0].requestId, 'r'.repeat(40))
  // khong co tin AI / mang rong / khong phai mang
  assert.deepEqual(F.attachRequestId([{ sender: 'user', text: 'q' }], 'R1'), [{ sender: 'user', text: 'q' }])
  assert.deepEqual(F.attachRequestId([], 'R1'), [])
  assert.deepEqual(F.attachRequestId(null, 'R1'), [])
})

test('hien nut: tin AI co requestId, khong user, khong phien cu thieu requestId, an sau 404', () => {
  assert.equal(F.canShowFeedback({ sender: 'ai', requestId: 'R1' }), true)
  assert.equal(F.canShowFeedback({ requestId: 'R1' }), true) // sender mac dinh ai nhu MessageBubble
  assert.equal(F.canShowFeedback({ sender: 'user', requestId: 'R1' }), false)
  assert.equal(F.canShowFeedback({ sender: 'ai' }), false) // phien cu trong chatSessions
  assert.equal(F.canShowFeedback({ sender: 'ai', requestId: '' }), false)
  assert.equal(F.canShowFeedback({ sender: 'ai', requestId: 'R1', feedbackHidden: true }), false)
  assert.equal(F.canShowFeedback(null), false)
  // phien cu doc tu localStorage (JSON) van hien thi binh thuong, chi khong co nut
  const cu = JSON.parse(JSON.stringify([{ sender: 'user', text: 'q' }, { sender: 'ai', text: 'a' }]))
  assert.equal(cu.filter(F.canShowFeedback).length, 0)
})

test('body: 👍 khong gui ly_do; 👎 cat khoang trang, rong -> bo, 500 dat, 501 chan, emoji/xuong dong', () => {
  assert.deepEqual(F.buildFeedbackBody(A), { ok: true, body: { user_id: 'chu-sp', request_id: 'req-1', vote: 'up' } })
  // doi sang 👍 kem ly do cu -> van bo ly_do (backend ghi NULL, ly do cu xoa)
  assert.equal('ly_do' in F.buildFeedbackBody({ ...A, lyDo: 'cu' }).body, false)
  const d = (lyDo) => F.buildFeedbackBody({ ...A, vote: 'down', lyDo })
  assert.equal('ly_do' in d(null).body, false)
  assert.equal('ly_do' in d('').body, false)
  assert.equal('ly_do' in d('  \n\t ').body, false)
  assert.equal(d('  sai so  ').body.ly_do, 'sai so')
  assert.equal(d('dong 1\ndong 2').body.ly_do, 'dong 1\ndong 2')
  // NBSP / tab dau-cuoi bi cat nhu strip() cua backend; chi NBSP -> bo ly_do
  assert.equal('ly_do' in d('  ').body, false)
  assert.equal(d('  sai\t').body.ly_do, 'sai')
  // NUL khong tu sua (backend 422 -> nhac nhe), khong lam vo body
  assert.equal(d('a\u0000b').ok, true)
  assert.equal(d('x'.repeat(500)).body.ly_do.length, 500)
  assert.deepEqual(d('x'.repeat(501)), { ok: false, reason: 'too_long' })
  assert.equal(d('  ' + 'ệ'.repeat(500) + '  ').ok, true)
  // emoji dem theo diem ma nhu Python: 500 emoji (1000 don vi UTF-16) van dat
  assert.equal(d('🙂'.repeat(500)).ok, true)
  assert.equal(d('🙂'.repeat(501)).ok, false)
  assert.equal(d('Sai số 😡 — 수량').body.ly_do, 'Sai số 😡 — 수량')
  // dau vao sai -> khong body
  assert.equal(F.buildFeedbackBody({ ...A, vote: 'meh' }).ok, false)
  assert.equal(F.buildFeedbackBody({ ...A, requestId: '' }).ok, false)
  assert.equal(F.buildFeedbackBody({ ...A, userId: '' }).ok, false)
  assert.equal(F.buildFeedbackBody().ok, false)
})

test('dem/cat ban nhap: 500 diem ma, khong cat doi emoji', () => {
  assert.equal(F.LY_DO_MAX, 500)
  assert.equal(F.countChars('🙂🙂'), 2)
  assert.equal(F.countChars(null), 0)
  assert.equal(F.clampLyDo('a'.repeat(600)).length, 500)
  const e = F.clampLyDo('🙂'.repeat(501))
  assert.equal(F.countChars(e), 500)
  assert.equal(e, '🙂'.repeat(500))
  assert.equal(F.clampLyDo('abc'), 'abc')
  assert.equal(F.clampLyDo(undefined), '')
})

test('gui: 200 -> ok, dung URL/header/body, 1 lan goi', async () => {
  const f = giaFetch(200)
  const r = await F.sendFeedback(f, 'http://be', 'KEY', { ...A, vote: 'down', lyDo: ' sai ' })
  assert.deepEqual(r, { status: 'ok', code: 200, lyDo: 'sai' })
  assert.equal(f.goi.length, 1)
  assert.equal(f.goi[0].url, 'http://be/feedback')
  assert.equal(f.goi[0].init.method, 'POST')
  assert.equal(f.goi[0].init.headers.Authorization, 'Bearer KEY')
  assert.deepEqual(f.goi[0].body, { user_id: 'chu-sp', request_id: 'req-1', vote: 'down', ly_do: 'sai' })
  // baseUrl rong (prod, nginx cung goc) -> duong dan tuong doi
  const g = giaFetch(200)
  await F.sendFeedback(g, '', 'K', A)
  assert.equal(g.goi[0].url, '/feedback')
  const up = await F.sendFeedback(giaFetch(200), '', 'K', A)
  assert.equal(up.lyDo, null)
})

test('gui: 404 -> hidden; 5xx/422/401 -> error; mang/timeout -> error; khong tu gui lai', async () => {
  for (const [hv, st] of [['404', 'hidden'], ['500', 'error'], ['503', 'error'], ['422', 'error'], ['401', 'error'],
    ['mang', 'error'], ['abort', 'error']]) {
    const f = giaFetch(hv)
    const r = await F.sendFeedback(f, '', 'K', A)
    assert.equal(r.status, st, hv)
    assert.equal(f.goi.length, 1, 'chi 1 lan goi: ' + hv)
  }
  const m = await F.sendFeedback(giaFetch('mang'), '', 'K', A)
  assert.equal(m.code, 'network')
  const f = giaFetch('treo')
  const t0 = Date.now()
  const r = await F.sendFeedback(f, '', 'K', A, { timeoutMs: 50 })
  assert.deepEqual(r, { status: 'error', code: 'timeout', lyDo: null })
  assert.ok(Date.now() - t0 < 2000)
  assert.equal(f.goi.length, 1)
  assert.equal(f.goi[0].init.signal.aborted, true, 'huy request khi qua gio')
  // fetch nem dong bo
  const nem = () => { throw new TypeError('boom') }
  assert.equal((await F.sendFeedback(nem, '', 'K', A)).status, 'error')
})

test('gui: dau vao sai -> khong goi mang (501 ky tu, vote la, rid rong)', async () => {
  for (const a of [{ ...A, vote: 'down', lyDo: 'x'.repeat(501) }, { ...A, vote: 'x' }, { ...A, requestId: '' },
    { ...A, userId: '' }]) {
    const f = giaFetch(200)
    const r = await F.sendFeedback(f, '', 'K', a)
    assert.equal(r.status, 'error')
    assert.equal(f.goi.length, 0)
  }
  assert.equal((await F.sendFeedback(null, '', 'K', A)).status, 'error')
})

test('cap nhat theo requestId: doi 👍<->👎, an sau 404, khong dung chi so', () => {
  const msgs = [{ sender: 'user', text: 'q' }, { sender: 'ai', requestId: 'R1' }, { sender: 'ai', requestId: 'R2' }]
  let s = F.patchByRequestId(msgs, 'R2', { feedback: { vote: 'up', lyDo: null } })
  assert.equal(s[2].feedback.vote, 'up')
  assert.equal(s[1].feedback, undefined)
  s = F.patchByRequestId(s, 'R2', { feedback: { vote: 'down', lyDo: 'sai' } })
  assert.deepEqual(s[2].feedback, { vote: 'down', lyDo: 'sai' })
  s = F.patchByRequestId(s, 'R2', { feedback: { vote: 'up', lyDo: null } })
  assert.deepEqual(s[2].feedback, { vote: 'up', lyDo: null })
  // xoa tin dau (chi so lech) van cap nhat dung tin
  s = F.patchByRequestId(s.slice(1), 'R1', { feedbackHidden: true })
  assert.equal(s[0].feedbackHidden, true)
  assert.equal(F.canShowFeedback(s[0]), false)
  assert.equal(F.canShowFeedback(s[1]), true)
  // requestId rong -> khong doi gi (khong lan sang tin khong co requestId)
  assert.deepEqual(F.patchByRequestId(msgs, '', { feedbackHidden: true }), msgs)
  assert.deepEqual(F.patchByRequestId(msgs, undefined, { feedbackHidden: true }), msgs)
  // luu/doc lai qua JSON (chatSessions) giu phieu -> F5 nut van sang
  const lai = JSON.parse(JSON.stringify(F.patchByRequestId(msgs, 'R1', { feedback: { vote: 'down', lyDo: 'x' } })))
  assert.equal(lai[1].feedback.vote, 'down')
  assert.equal(F.canShowFeedback(lai[1]), true)
})
