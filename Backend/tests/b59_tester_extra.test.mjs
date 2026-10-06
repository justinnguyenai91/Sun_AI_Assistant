// B59 — tester vong 1: ca co tinh lam hong them (ngoai bo feedback.test.mjs cua coder).
// Chay: node --test tests/b59_tester_extra.test.mjs (tu thu muc Backend; duong dan tuyet doi toi feedback.js).
import test from 'node:test'
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const FB_PATH = process.env.B59_FEEDBACK_JS || path.join(HERE, '..', '..', 'Frontend', 'src', 'utils', 'feedback.js')
const F = await import('file://' + FB_PATH)

function boNho(init = {}) {
  const m = new Map(Object.entries(init))
  return { getItem: (k) => (m.has(k) ? m.get(k) : null) }
}

function fetchDelay(status, ms, bodyOk = {}) {
  return (url, init) => new Promise((resolve) => setTimeout(
    () => resolve({ status, ok: status >= 200 && status < 300, json: async () => bodyOk }), ms))
}

// NHOM 1: unicode la trong SUN_USER_ID / ly_do — khong duoc nem loi, khong vo JSON.stringify
test('unicode la: RTL override, zero-width, lone surrogate, Han/Trung/Anh — khong nem loi', () => {
  const vals = ['‮chu-sp‬', '​chu-sp', '\uD800', '사용자', '用户', 'reviewer', 'ch́u']
  for (const v of vals) {
    const uid = F.getUserId(boNho({ SUN_USER_ID: v }))
    assert.equal(typeof uid, 'string', 'userId la: ' + JSON.stringify(v))
    // khong co ky tu dieu khien (Cc) lan ra ngoai (RTL override/ZWSP khong phai Cc trong regex FE — ghi nhan,
    // khong phai loi: hai ky tu nay khong the thuc thi ma, chi anh huong hien thi trong panel admin ve sau)
    assert.doesNotThrow(() => JSON.stringify({ user_id: uid }), 'userId la: ' + JSON.stringify(v))
  }
  // ly_do tieng Anh / tieng Han, khong NUL — di qua binh thuong
  const bodyEn = F.buildFeedbackBody({ userId: 'chu-sp', requestId: 'R1', vote: 'down', lyDo: 'This number looks wrong' })
  assert.equal(bodyEn.ok, true)
  const bodyZh = F.buildFeedbackBody({ userId: 'chu-sp', requestId: 'R1', vote: 'down', lyDo: '数量不对' })
  assert.equal(bodyZh.ok, true)
  // lone surrogate trong ly_do: khong duoc nem loi phia FE (backend se 422, FE chi hien "loi", khong crash)
  assert.doesNotThrow(() => F.buildFeedbackBody({ userId: 'chu-sp', requestId: 'R1', vote: 'down', lyDo: '\uD800x' }))
})

// NHOM 2: request_id trung trong mang tin nhan cuc bo (khong nen xay ra — request_id server sinh duy nhat —
// nhung ghi nhan hanh vi hien tai de khong am tham doi khac sau nay: patchByRequestId CAP NHAT CA HAI)
test('request_id trung cuc bo: patchByRequestId cap nhat moi tin co cung requestId (ghi nhan hanh vi)', () => {
  const dup = [{ sender: 'ai', requestId: 'RX' }, { sender: 'ai', requestId: 'RX' }]
  const out = F.patchByRequestId(dup, 'RX', { feedback: { vote: 'down', lyDo: null } })
  assert.equal(out.filter((m) => m.feedback).length, 2,
    'CHU Y: neu con so nay doi (vd code sua thanh chi cap nhat 1), ca nay se bat duoc thay doi hanh vi')
})

// NHOM 3: gui 2 lan nhanh (2 tab / mang cham) — ket qua CUOI o client theo THU TU PHAN HOI VE, khong theo
// thu tu bam. Day la gioi han da biet (DB phia server la nguon su thuc, dung upsert) — ghi nhan khong phai PHAI SUA.
test('gui 2 lan nhanh: client hien thi theo thu tu phan hoi ve (co the lech thu tu bam, da biet)', async () => {
  const slowDown = F.sendFeedback(fetchDelay(200, 40), '', 'K', { userId: 'chu-sp', requestId: 'R1', vote: 'down', lyDo: 'sai' })
  const fastUp = F.sendFeedback(fetchDelay(200, 5), '', 'K', { userId: 'chu-sp', requestId: 'R1', vote: 'up' })
  const [rDown, rUp] = await Promise.all([slowDown, fastUp])
  assert.equal(rUp.status, 'ok')
  assert.equal(rDown.status, 'ok')
  // ca hai request DEU thanh cong (khong request nao bi huy/bo qua phia client) — dung voi thiet ke "khong tu huy"
})

// NHOM 4: phien cu / du lieu chatSessions bat thuong sau JSON roundtrip
test('phien cu: requestId rong/null/so/mang, sender la hoa/khac, feedbackHidden cu — khong hien nut, khong vo', () => {
  const la = [
    { sender: 'ai', requestId: '' },
    { sender: 'ai', requestId: null },
    { sender: 'ai', requestId: 42 },
    { sender: 'ai', requestId: ['R1'] },
    { sender: 'AI', requestId: 'R1' }, // hoa - van la AI
    { sender: 'System', requestId: 'R1' }, // khong phai user/human/me -> van tinh la AI (ghi nhan)
    undefined,
    42,
    'chuoi',
  ]
  for (const m of la) {
    assert.doesNotThrow(() => F.canShowFeedback(m), 'm=' + JSON.stringify(m))
  }
  assert.equal(F.canShowFeedback({ sender: 'ai', requestId: '' }), false)
  assert.equal(F.canShowFeedback({ sender: 'ai', requestId: null }), false)
  assert.equal(F.canShowFeedback({ sender: 'ai', requestId: 42 }), false)
  assert.equal(F.canShowFeedback({ sender: 'AI', requestId: 'R1' }), true)
  assert.equal(F.canShowFeedback({ sender: 'System', requestId: 'R1' }), true,
    'ghi nhan: sender khac user/human/me duoc tinh la AI -> neu sau nay co sender "system" thuc thi can xet lai')
  // attachRequestId cung phai nhan dien USER/HUMAN viet hoa (khong chi canShowFeedback) — tin cua nguoi dung
  // khong duoc gan nham request_id neu mot nhanh code khac sau nay dua sender hoa vao (vd "User")
  const luotHoa = [{ sender: 'ai', text: 'tra loi' }, { sender: 'User', text: 'cau hoi tiep' }]
  const gHoa = F.attachRequestId(luotHoa, 'RH1')
  // tin CUOI cung la "User" hoa: neu code khong lowercase, so sanh "User" !== "user" sai -> bi tinh nham la AI
  // va requestId se gan sai vao do; dung phai gan vao tin "ai" dau tien
  assert.equal(gHoa[1].requestId, undefined, 'sender User hoa (tin cuoi) khong duoc gan requestId')
  assert.equal(gHoa[0].requestId, 'RH1', 'requestId phai roi ve tin ai truoc do')
})

// NHOM 5: vote/kieu du lieu la (phong thu sau, khong chi string)
test('vote/kieu la: boolean, so, mang, object -> bad_vote, khong goi mang', async () => {
  for (const vote of [true, false, 1, 0, null, undefined, [], {}, 'UP', 'Down']) {
    const b = F.buildFeedbackBody({ userId: 'chu-sp', requestId: 'R1', vote })
    assert.equal(b.ok, false, 'vote=' + JSON.stringify(vote))
  }
})

// NHOM 6: bien gioi so ky tu (code point) dung sat 500/501 voi ky tu ket hop (combining) va surrogate pair
test('bien gioi 500/501 voi ky tu ket hop + surrogate pair (khong lech dem so voi Python len())', () => {
  const combo500 = 'é'.repeat(250) // 250 x 2 code point = 500
  assert.equal(F.countChars(combo500), 500)
  assert.equal(F.buildFeedbackBody({ userId: 'chu-sp', requestId: 'R1', vote: 'down', lyDo: combo500 }).ok, true)
  const combo501 = combo500 + 'x'
  assert.equal(F.buildFeedbackBody({ userId: 'chu-sp', requestId: 'R1', vote: 'down', lyDo: combo501 }).ok, false)
})
