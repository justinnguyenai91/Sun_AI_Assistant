// Test logic thuan giao dien khao sat (B46). Chay: node --test src/khaosat/logic.test.mjs (tu Frontend/)
import test from 'node:test'
import assert from 'node:assert/strict'
import * as L from './logic.js'

// Mau rut gon dung dang GET /cau-hoi (khoi 2 -> 1 -> 4)
const N3 = [{ id: 'rat_can', label: 'Rất cần' }, { id: 'co_thi_tot', label: 'Có thì tốt' }, { id: 'khong_can', label: 'Không cần' }]
const Q = [
  { id: 'K2-SX-01', block: 2, type: 'need3', text: 'Câu 1', prompt: 'Anh/chị có cần hỏi Sun câu này không?', options: N3 },
  { id: 'K2-SX-02', block: 2, type: 'need3', text: 'Câu 2', prompt: 'p', options: N3 },
  { id: 'K2-SX-03', block: 2, type: 'need3', text: 'Câu 3', prompt: 'p', options: N3 },
  { id: 'K2-SX-04', block: 2, type: 'need3', text: 'Câu 4', prompt: 'p', options: N3 },
  { id: 'K2-TOP3', block: 2, type: 'pick3', options_from: 'need3_da_hien', options: [] },
  { id: 'K2-THEM', block: 2, type: 'text', required: false, options: [] },
  { id: 'K1-CACH-LAY', block: 1, type: 'current_state', repeat_for: 'top3', multi: true,
    options: [{ id: 'excel', label: 'Excel' }, { id: 'mes_tu_xem', label: 'MES' }] },
  { id: 'K1-THOI-GIAN', block: 1, type: 'choice', multi: false, options: [{ id: 'duoi_15p', label: '<15' }] },
  { id: 'K4-AI-LAM', block: 4, type: 'choice', multi: true, options: [{ id: 'tra_so', label: 'x' }, { id: 'khac', label: 'y' }] },
  { id: 'K4-GOP-Y', block: 4, type: 'text', required: false, options: [] },
]

function boNho() {
  const m = new Map()
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k),
    m,
  }
}

test('mo rong K1-CACH-LAY: chua co top3 -> 3 buoc cho, co top3 -> 3 buoc co item', () => {
  const s0 = L.moRong(Q, null)
  assert.equal(s0.length, 12)
  const cho = s0.filter((s) => s.q.id === 'K1-CACH-LAY')
  assert.equal(cho.length, 3)
  assert.ok(cho.every((s) => s.cho && s.item === null))
  const top = ['K2-SX-03', 'K2-SX-01', 'K2-SX-04']
  const s1 = L.moRong(Q, top)
  const k1 = s1.filter((s) => s.q.id === 'K1-CACH-LAY')
  assert.deepEqual(k1.map((s) => s.item), top)
  assert.deepEqual(k1.map((s) => s.key), top.map((t) => 'K1-CACH-LAY|' + t))
  assert.ok(k1.every((s) => !s.cho))
  // thu tu: K1-CACH-LAY nam dung cho cua no (sau K2-THEM, truoc K1-THOI-GIAN)
  const ids = s1.map((s) => s.q.id)
  assert.equal(ids.indexOf('K1-CACH-LAY'), ids.indexOf('K2-THEM') + 1)
  assert.equal(ids.lastIndexOf('K1-CACH-LAY') + 1, ids.indexOf('K1-THOI-GIAN'))
  // chi chon 2 cau -> 2 buoc
  assert.equal(L.moRong(Q, ['K2-SX-01', 'K2-SX-02']).filter((s) => s.q.id === 'K1-CACH-LAY').length, 2)
  assert.equal(L.nhanItem(Q, 'K2-SX-03'), 'Câu 3')
})

test('lua chon K2-TOP3 = moi cau need3 da hien, dung thu tu', () => {
  const o = L.luaChonTop3(Q)
  assert.deepEqual(o.map((x) => x.id), ['K2-SX-01', 'K2-SX-02', 'K2-SX-03', 'K2-SX-04'])
  assert.equal(o[1].label, 'Câu 2')
  assert.deepEqual(L.luaChonTop3(Q.filter((q) => q.block === 4)), [])
  // chon toi da 3
  let v = []
  for (const id of ['K2-SX-01', 'K2-SX-02', 'K2-SX-03', 'K2-SX-04']) v = L.batTat(v, id, 3)
  assert.deepEqual(v, ['K2-SX-01', 'K2-SX-02', 'K2-SX-03'])
  assert.deepEqual(L.batTat(v, 'K2-SX-02', 3), ['K2-SX-01', 'K2-SX-03'])
})

test('tien do va con ~N phut', () => {
  const steps = L.moRong(Q, null)
  let t = L.tienDo(steps, {}, 360)
  assert.deepEqual([t.xong, t.tong, t.con, t.phut, t.phanTram], [0, 12, 12, 6, 0])
  const a = { 'K2-SX-01|': 'rat_can', 'K2-SX-02|': 'khong_can', 'K2-SX-03|': 'rat_can' }
  t = L.tienDo(steps, a, 360)
  assert.deepEqual([t.xong, t.con, t.phut, t.phanTram], [3, 9, 5, 25])
  // con 1 buoc van hien >= 1 phut; xong het -> 0 phut, 100%
  const het = Object.fromEntries(L.moRong(Q, ['K2-SX-01']).map((s) => [s.key, 'x']))
  t = L.tienDo(L.moRong(Q, ['K2-SX-01']), het, 360)
  assert.deepEqual([t.con, t.phut, t.phanTram], [0, 0, 100])
  const gan = { ...het }
  delete gan['K4-GOP-Y|']
  assert.equal(L.tienDo(L.moRong(Q, ['K2-SX-01']), gan, 360).phut, 1)
  // buoc cho (chua co top3) khong bao gio tinh la xong
  assert.equal(L.tienDo(steps, { 'K1-CACH-LAY|?0': ['excel'] }, 360).xong, 0)
})

test('tim cau chua tra loi de lam tiep', () => {
  const steps = L.moRong(Q, null)
  assert.equal(L.cauChuaTraLoi(steps, {}), 0)
  const a = { 'K2-SX-01|': 'rat_can', 'K2-SX-02|': 'rat_can', 'K2-SX-04|': 'khong_can' }
  assert.equal(L.cauChuaTraLoi(steps, a), 2)
  // cau khong bat buoc da gui "" van la da tra loi
  const b = L.dapAnTuServer([
    { question_id: 'K2-SX-01', item: '', value: 'rat_can' }, { question_id: 'K2-SX-02', item: '', value: 'rat_can' },
    { question_id: 'K2-SX-03', item: '', value: 'rat_can' }, { question_id: 'K2-SX-04', item: '', value: 'rat_can' },
    { question_id: 'K2-TOP3', item: '', value: ['K2-SX-02', 'K2-SX-04'] }, { question_id: 'K2-THEM', item: '', value: '' },
    { question_id: 'K1-CACH-LAY', item: 'K2-SX-02', value: ['excel'] },
  ])
  const top = L.layTop3(Q, b)
  assert.deepEqual(top, ['K2-SX-02', 'K2-SX-04'])
  const s2 = L.moRong(Q, top)
  const i = L.cauChuaTraLoi(s2, b)
  assert.equal(s2[i].key, 'K1-CACH-LAY|K2-SX-04')
  // da xong het -> tra ve do dai (man cam on)
  const het = Object.fromEntries(s2.map((s) => [s.key, 'x']))
  assert.equal(L.cauChuaTraLoi(s2, het), s2.length)
  // chua co top3 -> dung o K2-TOP3 chu khong nhay vao buoc cho
  const c = { ...b }
  delete c['K2-TOP3|']
  assert.equal(L.moRong(Q, L.layTop3(Q, c))[L.cauChuaTraLoi(L.moRong(Q, L.layTop3(Q, c)), c)].q.id, 'K2-TOP3')
})

test('doi ngon ngu giu dap an va vi tri', () => {
  const a = { 'K2-SX-01|': 'rat_can', 'K2-TOP3|': ['K2-SX-01', 'K2-SX-03'], 'K1-CACH-LAY|K2-SX-01': ['excel'] }
  const s = L.moRong(Q, L.layTop3(Q, a))
  const vt = s.findIndex((x) => x.key === 'K1-CACH-LAY|K2-SX-03')
  const QEN = Q.map((q) => ({ ...q, text: q.text ? q.text.replace('Câu', 'Question') : q.text, prompt: q.prompt && 'Would you ask Sun this question?' }))
  const truoc = JSON.stringify(a)
  const r = L.doiNgonNgu(s, vt, QEN, a)
  assert.equal(JSON.stringify(r.answers), truoc)
  assert.equal(r.steps[r.viTri].key, 'K1-CACH-LAY|K2-SX-03')
  assert.equal(r.steps[0].q.text, 'Question 1')
  assert.equal(r.steps[0].q.prompt, 'Would you ask Sun this question?')
  assert.equal(L.nhanItem(QEN, r.steps[r.viTri].item), 'Question 3')
})

test('hang doi gui lai khi mat mang', async () => {
  const st = boNho()
  const k = 'abc'
  const b1 = { k, token: 't', question_id: 'K2-SX-01', item: '', value: 'rat_can' }
  const b2 = { k, token: 't', question_id: 'K2-TOP3', item: '', value: ['K2-SX-01'] }
  const b3 = { k, token: 't', question_id: 'K1-CACH-LAY', item: 'K2-SX-01', value: ['excel'] }
  L.themHangDoi(st, k, b1)
  L.themHangDoi(st, k, b2)
  L.themHangDoi(st, k, b3)
  // tra loi lai K2-SX-01 khi van mat mang: mot ban, ban moi, THAY TAI CHO (giu vi tri)
  assert.equal(L.themHangDoi(st, k, { ...b1, value: 'khong_can' }), 3)
  assert.deepEqual(L.docHangDoi(st, k).map((b) => b.question_id), ['K2-SX-01', 'K2-TOP3', 'K1-CACH-LAY'])
  assert.equal(L.docHangDoi(st, k)[0].value, 'khong_can')
  // van mat mang: khong mat gi, khong gui cau sau khi cau truoc chua gui duoc (giu thu tu top3 -> K1)
  const da = []
  let r = await L.guiHangDoi(st, k, async (b) => { da.push(b.question_id); return { ok: false, loiMang: true, status: 0 } })
  assert.deepEqual([r.daGui, r.con, da], [0, 3, ['K2-SX-01']])
  // server 503 / 429 cung giu lai
  r = await L.guiHangDoi(st, k, async () => ({ ok: false, status: 503 }))
  assert.equal(r.con, 3)
  r = await L.guiHangDoi(st, k, async () => ({ ok: false, status: 429 }))
  assert.equal(r.con, 3)
  // co mang lai: gui het theo thu tu, 422 bi bo (gui lai van hong), hang doi rong -> khoa bi xoa khoi store
  const thuTu = []
  r = await L.guiHangDoi(st, k, async (b) => {
    thuTu.push(b.question_id)
    return b.question_id === 'K1-CACH-LAY' ? { ok: false, status: 422 } : { ok: true, status: 200 }
  })
  assert.deepEqual(thuTu, ['K2-SX-01', 'K2-TOP3', 'K1-CACH-LAY'])
  assert.deepEqual([r.daGui, r.con, r.boQua.length, r.boQua[0].status], [2, 0, 1, 422])
  assert.deepEqual(L.docHangDoi(st, k), [])
  assert.equal(st.m.has('khaosat:hangdoi:abc'), false)
  // store hong JSON -> coi nhu rong, khong nem
  st.setItem('khaosat:hangdoi:abc', '{hong')
  assert.deepEqual(L.docHangDoi(st, k), [])
  // mo lai trang: dap an chua gui tinh la da tra loi
  const g = L.gopHangDoi({ 'K2-SX-01|': 'rat_can' }, [b2, { ...b1, value: 'khong_can' }])
  assert.deepEqual(g, { 'K2-SX-01|': 'khong_can', 'K2-TOP3|': ['K2-SX-01'] })
  assert.ok(L.nenGuiLai({ loiMang: true }) && !L.nenGuiLai({ status: 403 }) && !L.nenGuiLai({ status: 404 }))
})

test('hang doi: top3 moi luon dung truoc moi muc K1, rac trong hang doi bi bo', () => {
  const st = boNho()
  const k = 'q'
  // top3 cu da gui online; K1 xep hang khi mat mang; roi quay lai doi top3 (chua co trong hang doi)
  L.themHangDoi(st, k, { question_id: 'K2-SX-01', item: '', value: 'rat_can' }, 'K2-TOP3')
  L.themHangDoi(st, k, { question_id: 'K1-CACH-LAY', item: 'K2-SX-01', value: ['excel'] }, 'K2-TOP3')
  L.themHangDoi(st, k, { question_id: 'K1-CACH-LAY', item: 'K2-SX-02', value: ['excel'] }, 'K2-TOP3')
  L.themHangDoi(st, k, { question_id: 'K2-TOP3', item: '', value: ['K2-SX-01', 'K2-SX-02'] }, 'K2-TOP3')
  assert.deepEqual(L.docHangDoi(st, k).map((b) => L.khoa(b.question_id, b.item)),
    ['K2-SX-01|', 'K2-TOP3|', 'K1-CACH-LAY|K2-SX-01', 'K1-CACH-LAY|K2-SX-02'])
  // top3 da o truoc K1 -> thay tai cho, khong xe dich
  L.themHangDoi(st, k, { question_id: 'K2-TOP3', item: '', value: ['K2-SX-02'] }, 'K2-TOP3')
  assert.deepEqual(L.docHangDoi(st, k)[1].value, ['K2-SX-02'])
  // khong co pick3Id: van thay tai cho, khong sap lai
  L.themHangDoi(st, k, { question_id: 'K1-CACH-LAY', item: 'K2-SX-01', value: ['mes_tu_xem'] })
  assert.deepEqual(L.docHangDoi(st, k)[2].value, ['mes_tu_xem'])
  st.setItem('khaosat:hangdoi:q', JSON.stringify([null, 'x', 1, [], {}, { question_id: 5 }, { question_id: 'a', item: 2 },
    { question_id: 'K4-GOP-Y', item: '', value: '' }]))
  assert.deepEqual(L.docHangDoi(st, k), [{ question_id: 'K4-GOP-Y', item: '', value: '' }])
})

test('tinh lai steps sau khi luu pick3', () => {
  const a = {
    'K2-SX-01|': 'rat_can', 'K2-TOP3|': ['K2-SX-01', 'K2-SX-02', 'K2-SX-03'],
    'K1-CACH-LAY|K2-SX-01': ['excel'], 'K1-CACH-LAY|K2-SX-02': ['mes_tu_xem'], 'K1-THOI-GIAN|': 'duoi_15p',
  }
  const r = L.sauKhiLuuTop3(Q, a, ['K2-SX-02', 'K2-SX-04'])
  assert.deepEqual(r.answers['K2-TOP3|'], ['K2-SX-02', 'K2-SX-04'])
  assert.equal('K1-CACH-LAY|K2-SX-01' in r.answers, false)
  assert.deepEqual(r.answers['K1-CACH-LAY|K2-SX-02'], ['mes_tu_xem'])
  assert.equal(r.answers['K1-THOI-GIAN|'], 'duoi_15p')
  assert.equal(r.answers['K2-SX-01|'], 'rat_can')
  assert.deepEqual(r.steps.filter((s) => s.q.id === 'K1-CACH-LAY').map((s) => s.item), ['K2-SX-02', 'K2-SX-04'])
  assert.equal(r.steps.length, 11)
  // khong sua doi tuong goc
  assert.deepEqual(a['K2-TOP3|'], ['K2-SX-01', 'K2-SX-02', 'K2-SX-03'])
  assert.ok('K1-CACH-LAY|K2-SX-01' in a)
})

test('tu sang cau sau, hop le, phien, chu', () => {
  const q = Object.fromEntries(Q.map((x) => [x.id, x]))
  assert.ok(L.tuDongSang(q['K2-SX-01']) && L.tuDongSang(q['K1-THOI-GIAN']) && L.tuDongSang({ type: 'scale5' }))
  assert.ok(!L.tuDongSang(q['K2-TOP3']) && !L.tuDongSang(q['K4-AI-LAM']) && !L.tuDongSang(q['K2-THEM'])
    && !L.tuDongSang(q['K1-CACH-LAY']))
  assert.ok(L.hopLe(q['K2-THEM'], '') && !L.hopLe({ type: 'text', required: true }, '  '))
  assert.ok(!L.hopLe(q['K2-THEM'], 'a'.repeat(2001)))
  assert.ok(!L.hopLe(q['K2-TOP3'], []) && !L.hopLe(q['K2-TOP3'], ['a', 'b', 'c', 'd']) && L.hopLe(q['K2-TOP3'], ['a']))
  assert.ok(!L.hopLe(q['K4-AI-LAM'], []) && L.hopLe(q['K4-AI-LAM'], ['tra_so']))
  assert.ok(L.hopLe(q['K1-THOI-GIAN'], 'duoi_15p') && !L.hopLe(q['K1-THOI-GIAN'], 'x'))
  assert.equal(L.docK('?k=%20abc%20&x=1'), 'abc')
  assert.equal(L.docK(''), '')
  const st = boNho()
  assert.equal(L.docPhien(st, 'k1'), null)
  L.luuPhien(st, 'k1', { token: 'tok', lang: 'ko' })
  L.themHangDoi(st, 'k1', { question_id: 'a', item: '', value: 1 })
  assert.deepEqual(L.docPhien(st, 'k1'), { token: 'tok', lang: 'ko' })
  assert.equal(L.docPhien(st, 'k2'), null)
  L.xoaPhien(st, 'k1')
  assert.equal(L.docPhien(st, 'k1'), null)
  assert.deepEqual(L.docHangDoi(st, 'k1'), [])
  const B = { vi: { a: 'Câu {a}/{b}', chi_vi: 'x' }, en: { a: 'Q {a}/{b}' }, ko: { a: '{a}/{b}번' } }
  assert.equal(L.chu(B, 'en', 'a', { a: 2, b: 9 }), 'Q 2/9')
  assert.equal(L.chu(B, 'ko', 'chi_vi'), 'x')
  assert.equal(L.nhan({ id: 'Staff', vi: 'Nhân viên', en: 'Staff', ko: '사원' }, 'ko'), '사원')
})

test('B46b: loi -> khoa chu.json theo ma, khong dung detail cua server', () => {
  assert.equal(L.khoaLoi({ ok: false, status: 0, loiMang: true }, 'loi_luu'), 'loi_mat_mang')
  assert.equal(L.khoaLoi(null, 'loi_luu'), 'loi_mat_mang')
  assert.equal(L.khoaLoi({ status: 403, data: { detail: 'link khao sat sai' } }, 'loi_luu'), 'loi_link_sai')
  assert.equal(L.khoaLoi({ status: 422, data: { detail: 'lua chon la: x' } }, 'loi_luu'), 'loi_luu')
  assert.equal(L.khoaLoi({ status: 422 }, 'loi_bat_dau'), 'loi_bat_dau')
  assert.equal(L.khoaLoi({ status: 413 }, 'loi_luu'), 'loi_luu')
  assert.equal(L.khoaLoi({ status: 429 }, 'loi_luu'), 'loi_qua_nhanh')
  for (const s of [500, 502, 503, 504]) assert.equal(L.khoaLoi({ status: s }, 'loi_luu'), 'loi_may_chu')
  // B49b: link tron chua co vong mo -> cau rieng, khong bao "link sai"
  assert.equal(L.khoaLoi({ status: 403, data: { detail: 'chua mo vong' } }, 'loi_luu'), 'loi_chua_mo_vong')
  assert.equal(L.khoaLoi({ status: 403, data: null }, 'loi_luu'), 'loi_link_sai')
})

test('B49b: khoa luu theo vong, khac khoa link_key', () => {
  assert.equal(L.khoaVong(3), 'r3')
  assert.notEqual(L.khoaVong(3), L.khoaVong(4))
  const st = boNho()
  L.luuPhien(st, L.khoaVong(3), { token: 't3', lang: 'vi' })
  assert.ok(st.m.has('khaosat:phien:r3'))
  assert.equal(L.docPhien(st, L.khoaVong(4)), null)
})

test('B49b: chuyen phien + hang doi cu (theo link_key) sang khoa vong', () => {
  const st = boNho()
  const K = 'linkKeyCu_abcdefghijklmnopqrstuv'
  L.luuPhien(st, K, { token: 'tok-cu', lang: 'ko' })
  L.themHangDoi(st, K, { k: K, token: 'tok-cu', question_id: 'K2-SX-01', item: '', value: 'rat_can' })
  L.themHangDoi(st, K, { k: K, token: 'tok-cu', question_id: 'K2-TOP3', item: '', value: ['K2-SX-01'] })
  assert.equal(L.chuyenPhienCu(st, K, 7), true)
  assert.deepEqual(L.docPhien(st, 'r7'), { token: 'tok-cu', lang: 'ko' })
  assert.deepEqual(L.docHangDoi(st, 'r7').map((b) => b.question_id), ['K2-SX-01', 'K2-TOP3'])
  // khoa cu da bo -> lan sau khong chuyen lai, khong nhan doi hang doi
  assert.equal(L.docPhien(st, K), null)
  assert.deepEqual(L.docHangDoi(st, K), [])
  assert.equal(L.chuyenPhienCu(st, K, 7), false)
  assert.equal(L.docHangDoi(st, 'r7').length, 2)
  // khoa vong da co phien -> khong ghi de, giu nguyen phien cu o cho cu
  L.luuPhien(st, K, { token: 'tok-khac', lang: 'vi' })
  assert.equal(L.chuyenPhienCu(st, K, 7), false)
  assert.equal(L.docPhien(st, 'r7').token, 'tok-cu')
  assert.equal(L.docPhien(st, K).token, 'tok-khac')
  // khong k / khong round_id / khong co phien cu -> khong lam gi
  assert.equal(L.chuyenPhienCu(st, '', 7), false)
  assert.equal(L.chuyenPhienCu(st, K, null), false)
  assert.equal(L.chuyenPhienCu(st, 'khong-co', 8), false)
  assert.equal(L.docPhien(st, 'r8'), null)
  // phien cu khong co hang doi -> chi chuyen phien
  const st2 = boNho()
  L.luuPhien(st2, K, { token: 'x', lang: 'vi' })
  assert.equal(L.chuyenPhienCu(st2, K, 1), true)
  assert.deepEqual(L.docHangDoi(st2, 'r1'), [])
  assert.equal(st2.m.has('khaosat:hangdoi:r1'), false)
  // ghi khoa moi hong (bo nho day) -> nem, phien cu van con
  const st3 = boNho()
  L.luuPhien(st3, K, { token: 'y', lang: 'vi' })
  const set = st3.setItem
  st3.setItem = () => { const e = new Error('day'); e.name = 'QuotaExceededError'; throw e }
  assert.throws(() => L.chuyenPhienCu(st3, K, 2), { name: 'QuotaExceededError' })
  st3.setItem = set
  assert.equal(L.docPhien(st3, K).token, 'y')
  // lan chuyen truoc dut o buoc xoa khoa cu, khoa vong da co phien CUNG token -> chi xoa khoa cu, KHONG gop hang
  // doi cu (da chep / da gui / nguoi dung da sua — gop lai se de dap an moi)
  const st4 = boNho()
  L.luuPhien(st4, K, { token: 'z', lang: 'vi' })
  L.themHangDoi(st4, K, { question_id: 'A', item: '', value: 'cu' })
  L.themHangDoi(st4, K, { question_id: 'B', item: '', value: 'cu' })
  L.luuPhien(st4, 'r5', { token: 'z', lang: 'en' })
  L.themHangDoi(st4, 'r5', { question_id: 'A', item: '', value: 'moi' })
  assert.equal(L.chuyenPhienCu(st4, K, 5), true)
  assert.deepEqual(L.docHangDoi(st4, 'r5').map((b) => [b.question_id, b.value]), [['A', 'moi']])
  assert.equal(L.docPhien(st4, 'r5').lang, 'en')
  assert.equal(L.docPhien(st4, K), null)
  assert.deepEqual(L.docHangDoi(st4, K), [])
})

test('B49b: bat/tat nha may — mot hoac ca hai, giu thu tu danh-muc', () => {
  const TT = ['TMS', 'DJVN']
  let v = []
  v = L.boNhaMay(v, 'DJVN', TT)
  assert.deepEqual(v, ['DJVN'])
  v = L.boNhaMay(v, 'TMS', TT)
  assert.deepEqual(v, ['TMS', 'DJVN'])
  v = L.boNhaMay(v, 'TMS', TT)
  assert.deepEqual(v, ['DJVN'])
  v = L.boNhaMay(v, 'DJVN', TT)
  assert.deepEqual(v, [])
  // khong thuTu -> theo thu tu bam; ds khong phai mang -> coi nhu rong
  assert.deepEqual(L.boNhaMay(['DJVN'], 'TMS'), ['DJVN', 'TMS'])
  assert.deepEqual(L.boNhaMay(null, 'TMS', TT), ['TMS'])
  // id khong co trong danh-muc bi loc khi co thuTu
  assert.deepEqual(L.boNhaMay([], 'HN', TT), [])
})
