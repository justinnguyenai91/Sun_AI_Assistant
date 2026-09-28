// Ca pha cua tester cho logic giao dien khao sat B46 (Frontend/src/khaosat/logic.js).
// Chay: node --test tests/khaosat_pha.test.mjs (tu Backend/) — test_khaosat_ui.py goi file nay.
// Mo phong dung trinh tu App.jsx (traLoi -> locHangDoi -> luu -> themHangDoi / guiHangDoi) voi server gia
// co luat that cua Khaosat/api.py: K1-CACH-LAY chi nhan item nam trong K2-TOP3 DA LUU, nguoc lai 422.
import test from 'node:test'
import assert from 'node:assert/strict'
import * as L from '../../Frontend/src/khaosat/logic.js'

const N3 = [{ id: 'rat_can', label: 'R' }, { id: 'co_thi_tot', label: 'C' }, { id: 'khong_can', label: 'K' }]
const Q = [
  { id: 'A', block: 2, type: 'need3', text: 'Câu A', options: N3 },
  { id: 'B', block: 2, type: 'need3', text: 'Câu B', options: N3 },
  { id: 'C', block: 2, type: 'need3', text: 'Câu C', options: N3 },
  { id: 'D', block: 2, type: 'need3', text: 'Câu D', options: N3 },
  { id: 'K2-TOP3', block: 2, type: 'pick3', options_from: 'need3_da_hien', options: [] },
  { id: 'K1-CACH-LAY', block: 1, type: 'current_state', repeat_for: 'top3', multi: true,
    options: [{ id: 'excel', label: 'Excel' }] },
  { id: 'K4-GOP-Y', block: 4, type: 'text', required: false, options: [] },
]
const QEN = Q.map((q) => ({ ...q, text: (q.text || '').replace('Câu', 'Question') }))
const K = 'link1'

function boNho() {
  const m = new Map()
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k), m }
}

// server gia: luat top3 cua api.py; mang = false -> loi mang
function serverGia() {
  const s = { top3: null, luu: {}, nhan: [], mang: true }
  s.gui = async (b) => {
    if (!s.mang) return { ok: false, status: 0, loiMang: true }
    if (b.question_id === 'K2-TOP3') {
      s.top3 = b.value
      for (const key of Object.keys(s.luu)) if (key.startsWith('K1-CACH-LAY|') && !b.value.includes(key.split('|')[1])) delete s.luu[key]
    } else if (b.question_id === 'K1-CACH-LAY' && !(s.top3 && s.top3.includes(b.item))) {
      s.nhan.push('422:' + b.item)
      return { ok: false, status: 422 }
    }
    s.luu[L.khoa(b.question_id, b.item)] = b.value
    s.nhan.push(L.khoa(b.question_id, b.item))
    return { ok: true, status: 200 }
  }
  return s
}

// Dung trinh tu App.jsx: luu(body) khi hang doi con -> them roi xa; khong con -> gui thang, loi mang -> them
async function luu(store, sv, body) {
  if (L.docHangDoi(store, K).length) {
    L.themHangDoi(store, K, body)
    return L.guiHangDoi(store, K, sv.gui)
  }
  const r = await sv.gui(body)
  if (!r.ok && L.nenGuiLai(r)) L.themHangDoi(store, K, body)
  return { boQua: r.ok || L.nenGuiLai(r) ? [] : [{ body, status: r.status }] }
}
// traLoi cua App.jsx cho cau pick3: loc hang doi truoc roi luu
async function chonTop3(store, sv, top3) {
  L.locHangDoi(store, K, (b) => b.question_id !== 'K1-CACH-LAY' || top3.includes(b.item))
  return luu(store, sv, { k: K, token: 't', question_id: 'K2-TOP3', item: '', value: top3 })
}
const k1 = (item, v = ['excel']) => ({ k: K, token: 't', question_id: 'K1-CACH-LAY', item, value: v })

test('pha 1: mat mang tu K2-TOP3, tra loi K1 roi CO MANG -> TOP3 toi truoc, khong mat cau nao', async () => {
  const st = boNho(), sv = serverGia()
  sv.mang = false
  await chonTop3(st, sv, ['A', 'B', 'C'])
  await luu(st, sv, k1('A'))
  await luu(st, sv, k1('B'))
  assert.deepEqual(L.docHangDoi(st, K).map((b) => b.question_id), ['K2-TOP3', 'K1-CACH-LAY', 'K1-CACH-LAY'])
  sv.mang = true
  const r = await L.guiHangDoi(st, K, sv.gui)
  assert.deepEqual(r, { daGui: 3, con: 0, boQua: [] })
  assert.deepEqual(sv.nhan, ['K2-TOP3|', 'K1-CACH-LAY|A', 'K1-CACH-LAY|B'])
  assert.equal(st.getItem('khaosat:hangdoi:' + K), null)
})

test('pha 2: mat mang, quay lai DOI top3 sau khi da tra loi K1 -> khi co mang khong 422, khong mat K1 cua cau con giu', async () => {
  const st = boNho(), sv = serverGia()
  sv.mang = false
  await chonTop3(st, sv, ['A', 'B', 'C'])
  await luu(st, sv, k1('A'))
  await luu(st, sv, k1('B'))
  await chonTop3(st, sv, ['A', 'D'])            // bo B, C; them D; A giu
  const hd = L.docHangDoi(st, K)
  assert.ok(!hd.some((b) => b.item === 'B'), 'K1|B phai bi bo khoi hang doi')
  // K2-TOP3 phai dung TRUOC moi K1-CACH-LAY trong hang doi
  const iTop = hd.findIndex((b) => b.question_id === 'K2-TOP3')
  const iK1 = hd.findIndex((b) => b.question_id === 'K1-CACH-LAY')
  assert.ok(iK1 < 0 || iTop < iK1, 'thu tu hang doi: ' + hd.map((b) => L.khoa(b.question_id, b.item)).join(', '))
  sv.mang = true
  const r = await L.guiHangDoi(st, K, sv.gui)
  assert.deepEqual(r.boQua, [], 'server tu choi: ' + sv.nhan.join(', '))
  assert.deepEqual(sv.luu['K1-CACH-LAY|A'], ['excel'], 'dap an K1 cua cau A bi mat')
  assert.deepEqual(sv.top3, ['A', 'D'])
})

test('pha 3: mang dut GIUA luc xa hang doi -> giu phan con lai dung thu tu, lan sau gui tiep', async () => {
  const st = boNho(), sv = serverGia()
  sv.mang = false
  await chonTop3(st, sv, ['A', 'B'])
  await luu(st, sv, k1('A'))
  await luu(st, sv, k1('B'))
  let dem = 0
  const guiChap = async (b) => (++dem === 2 ? { ok: false, status: 0, loiMang: true } : (sv.mang = true, sv.gui(b)))
  const r1 = await L.guiHangDoi(st, K, guiChap)
  assert.deepEqual([r1.daGui, r1.con], [1, 2])
  assert.deepEqual(L.docHangDoi(st, K).map((b) => b.item), ['A', 'B'])
  const r2 = await L.guiHangDoi(st, K, sv.gui)
  assert.deepEqual([r2.daGui, r2.con, r2.boQua.length], [2, 0, 0])
  // 503 / 429 cung la gui lai; 422 thi bo
  assert.ok(L.nenGuiLai({ status: 503 }) && L.nenGuiLai({ status: 429 }) && !L.nenGuiLai({ status: 422 }))
})

test('pha 4: tra loi lai cung cau K1 khi mat mang -> chi giu ban moi nhat', async () => {
  const st = boNho(), sv = serverGia()
  sv.mang = false
  await chonTop3(st, sv, ['A'])
  await luu(st, sv, k1('A', ['excel']))
  await luu(st, sv, k1('A', ['khac']))
  const hd = L.docHangDoi(st, K)
  assert.equal(hd.length, 2)
  assert.deepEqual(hd[1].value, ['khac'])
})

test('pha 5: localStorage hong JSON / sai kieu -> khong nem, coi nhu trong', () => {
  const st = boNho()
  for (const rac of ['{hong', '{}', '42', '"chuoi"', 'null', 'true']) {
    st.setItem('khaosat:hangdoi:' + K, rac)
    assert.deepEqual(L.docHangDoi(st, K), [], rac)
    st.setItem('khaosat:phien:' + K, rac)
    assert.equal(L.docPhien(st, K), null, rac)
  }
  st.setItem('khaosat:phien:' + K, JSON.stringify({ token: '' }))
  assert.equal(L.docPhien(st, K), null)
  st.setItem('khaosat:phien:' + K, JSON.stringify({ token: 123 }))
  assert.equal(L.docPhien(st, K), null)
  // localStorage bi xoa sach giua chung
  st.m.clear()
  assert.deepEqual(L.docHangDoi(st, K), [])
  assert.equal(L.themHangDoi(st, K, k1('A')), 1)
})

test('pha 6: hang doi la mang nhung phan tu rac ([null], ["x"]) -> them / gop / gui khong nem', async () => {
  const st = boNho()
  for (const rac of ['[null]', '["x"]', '[1,{}]']) {
    st.setItem('khaosat:hangdoi:' + K, rac)
    assert.doesNotThrow(() => L.themHangDoi(st, K, k1('A')), 'themHangDoi voi ' + rac)
    st.setItem('khaosat:hangdoi:' + K, rac)
    assert.doesNotThrow(() => L.gopHangDoi({}, L.docHangDoi(st, K)), 'gopHangDoi voi ' + rac)
    st.setItem('khaosat:hangdoi:' + K, rac)
    assert.doesNotThrow(() => L.locHangDoi(st, K, (b) => b.question_id !== 'K1-CACH-LAY'), 'locHangDoi voi ' + rac)
  }
})

test('pha 7: doi top3 sau khi da tra loi K1 (online) -> buoc tinh lai, khong con item cu, tro toi cau moi', () => {
  let ans = { 'K2-TOP3|': ['A', 'B', 'C'], 'K1-CACH-LAY|A': ['excel'], 'K1-CACH-LAY|B': ['excel'], 'K1-CACH-LAY|C': ['excel'] }
  const r = L.sauKhiLuuTop3(Q, ans, ['C', 'D'])
  assert.deepEqual(Object.keys(r.answers).filter((x) => x.startsWith('K1')).sort(), ['K1-CACH-LAY|C'])
  const items = r.steps.filter((s) => s.q.id === 'K1-CACH-LAY').map((s) => s.item)
  assert.deepEqual(items, ['C', 'D'])
  // cau chua tra loi dau tien = K1|D (sau khi 4 need3 + top3 + K1|C da xong)
  ans = { ...r.answers, A: 'rat_can', 'B|': 'rat_can', 'A|': 'rat_can', 'C|': 'rat_can', 'D|': 'rat_can' }
  assert.equal(r.steps[L.cauChuaTraLoi(r.steps, ans)].key, 'K1-CACH-LAY|D')
})

test('pha 8: doi ngon ngu giua chung giu dap an + vi tri (ke ca dang o K1 co item)', () => {
  const top = ['B', 'A']
  const ans = { 'A|': 'rat_can', 'K2-TOP3|': top, 'K1-CACH-LAY|B': ['excel'] }
  const st = L.moRong(Q, top)
  const i = st.findIndex((s) => s.key === 'K1-CACH-LAY|A')
  const d = L.doiNgonNgu(st, i, QEN, ans)
  assert.equal(d.steps[d.viTri].key, 'K1-CACH-LAY|A')
  assert.equal(d.answers, ans)
  assert.equal(d.steps[0].q.text, 'Question A')
  // vi tri ngoai tam (da xong) -> khong vuot qua so buoc
  const d2 = L.doiNgonNgu(st, st.length + 5, QEN, ans)
  assert.ok(d2.viTri <= d2.steps.length)
})

test('pha 9: link / chu / nhan bien — k rong, khoang trang, thieu khoa ngon ngu', () => {
  assert.equal(L.docK(''), '')
  assert.equal(L.docK('?k='), '')
  assert.equal(L.docK('?k=%20%20'), '')
  assert.equal(L.docK('?x=1'), '')
  assert.equal(L.docK('?k=%20abc%20&k=zzz'), 'abc')
  const bang = { vi: { a: 'Xin {ten}', b: 'chỉ vi' }, en: { a: 'Hi {ten}' }, ko: {} }
  assert.equal(L.chu(bang, 'ko', 'b'), 'chỉ vi')
  assert.equal(L.chu(bang, 'en', 'a'), 'Hi {ten}')
  assert.equal(L.chu(bang, 'en', 'a', { ten: 0 }), 'Hi 0')
  assert.equal(L.chu(bang, 'fr', 'khong_co'), 'khong_co')
  assert.equal(L.nhan({ id: 'X', vi: 'Việt', ko: null }, 'ko'), 'Việt')
  assert.equal(L.nhan(null, 'vi'), '')
})

test('pha 10: hopLe bien — text 2000/2001, chi khoang trang, pick3 0/4 lua chon, scale5 ngoai tam', () => {
  const t = { type: 'text', required: true }, tn = { type: 'text', required: false }
  assert.ok(L.hopLe(t, 'x'.repeat(2000)))
  assert.ok(!L.hopLe(t, 'x'.repeat(2001)))
  assert.ok(!L.hopLe(t, '   \n'))
  assert.ok(L.hopLe(tn, ''))
  assert.ok(!L.hopLe(t, null))
  const p = { type: 'pick3' }
  assert.ok(!L.hopLe(p, []) && !L.hopLe(p, ['A', 'B', 'C', 'D']) && L.hopLe(p, ['A']))
  const s = { type: 'scale5' }
  assert.ok(!L.hopLe(s, 0) && !L.hopLe(s, 6) && !L.hopLe(s, 2.5) && !L.hopLe(s, '3') && L.hopLe(s, 5))
  const c = { type: 'choice', options: [{ id: 'a' }] }
  assert.ok(!L.hopLe(c, 'b') && L.hopLe(c, 'a') && !L.hopLe({ type: 'choice' }, 'a'))
  assert.ok(!L.hopLe({ type: 'choice', multi: true }, []))
  // batTat: pick3 khong vuot 3, bam lai thi bo
  let v = ['A', 'B', 'C']
  assert.deepEqual(L.batTat(v, 'D', 3), v)
  assert.deepEqual(L.batTat(v, 'B', 3), ['A', 'C'])
  assert.deepEqual(L.batTat(null, 'A', 3), ['A'])
})

test('pha 11: tien do — so_giay 0 / am, bang cau trong khong NaN', () => {
  const st = L.moRong(Q, null)
  for (const g of [0, -10]) {
    const td = L.tienDo(st, {}, g)
    assert.ok(Number.isFinite(td.phut), 'phut=' + td.phut + ' voi so_giay=' + g)
  }
  const tr = L.tienDo([], {}, 100)
  assert.deepEqual([tr.tong, tr.phut, tr.phanTram], [0, 0, 100])
  assert.equal(L.cauChuaTraLoi([], {}), 0)
  // buoc giu cho (chua co top3) khong bao gio tinh la da tra loi
  assert.ok(!L.daTraLoi({ key: 'K1-CACH-LAY|?0', cho: true }, { 'K1-CACH-LAY|?0': 1 }))
})

// ---------------------------------------------------------------- vong 2 (B46): dung dung trinh tu App.jsx moi
// (themHangDoi co pick3Id; loi ghi localStorage bi catch o chuoi luu -> App chi bat co boNhoDay, body khong giu o dau khac)
async function luu2(store, sv, body, baoLoi = (e) => { throw e }) {
  try {
    if (L.docHangDoi(store, K).length) {
      L.themHangDoi(store, K, body, 'K2-TOP3')
      return await L.guiHangDoi(store, K, sv.gui)
    }
    const r = await sv.gui(body)
    if (!r.ok && L.nenGuiLai(r)) L.themHangDoi(store, K, body, 'K2-TOP3')
  } catch (e) {
    baoLoi(e)
  }
}
async function chonTop3v2(store, sv, top3, baoLoi) {
  try {
    L.locHangDoi(store, K, (b) => b.question_id !== 'K1-CACH-LAY' || top3.includes(b.item))
  } catch (e) {
    (baoLoi || ((x) => { throw x }))(e)
  }
  return luu2(store, sv, { k: K, token: 't', question_id: 'K2-TOP3', item: '', value: top3 }, baoLoi)
}

test('pha 12: TOP3 da gui online, mat mang, DOI top3 HAI LAN lien tiep -> K2-TOP3 luon dung truoc moi K1, 0 lan 422', async () => {
  const st = boNho(), sv = serverGia()
  await chonTop3v2(st, sv, ['A', 'B', 'C'])       // online: gui thang
  sv.mang = false
  await luu2(st, sv, k1('A'))
  await luu2(st, sv, k1('B'))
  await chonTop3v2(st, sv, ['B', 'D'])           // lan doi 1: bo A, C; them D
  await luu2(st, sv, k1('D'))
  await chonTop3v2(st, sv, ['D', 'A'])           // lan doi 2: bo B; A quay lai
  await luu2(st, sv, k1('A', ['khac']))
  const hd = L.docHangDoi(st, K).map((b) => L.khoa(b.question_id, b.item))
  assert.equal(hd.filter((x) => x === 'K2-TOP3|').length, 1, 'chi 1 ban K2-TOP3: ' + hd)
  assert.equal(hd[0], 'K2-TOP3|', 'K2-TOP3 phai dau hang doi: ' + hd)
  sv.mang = true
  const r = await L.guiHangDoi(st, K, sv.gui)
  assert.deepEqual(r.boQua, [], 'server tu choi: ' + sv.nhan.join(', '))
  assert.deepEqual(sv.top3, ['D', 'A'])
  assert.deepEqual(Object.keys(sv.luu).filter((x) => x.startsWith('K1')).sort(), ['K1-CACH-LAY|A', 'K1-CACH-LAY|D'])
  assert.deepEqual(sv.luu['K1-CACH-LAY|A'], ['khac'], 'K1|A phai la ban moi nhat')
})

test('pha 13: doi top3 hai lan khi hang doi CHUA co TOP3 nhung co K1 cu va K1 moi xen ke -> top3 chen truoc K1 dau tien', () => {
  const st = boNho()
  L.themHangDoi(st, K, k1('A'), 'K2-TOP3')
  L.themHangDoi(st, K, { k: K, token: 't', question_id: 'K4-GOP-Y', item: '', value: 'x' }, 'K2-TOP3')
  L.themHangDoi(st, K, { k: K, token: 't', question_id: 'K2-TOP3', item: '', value: ['A', 'B'] }, 'K2-TOP3')
  L.themHangDoi(st, K, k1('B'), 'K2-TOP3')
  L.themHangDoi(st, K, { k: K, token: 't', question_id: 'K2-TOP3', item: '', value: ['B', 'A'] }, 'K2-TOP3')
  const hd = L.docHangDoi(st, K)
  assert.deepEqual(hd.map((b) => L.khoa(b.question_id, b.item)),
    ['K2-TOP3|', 'K1-CACH-LAY|A', 'K4-GOP-Y|', 'K1-CACH-LAY|B'])
  assert.deepEqual(hd[0].value, ['B', 'A'])
  // khong co pick3Id (bo cau khong co pick3) -> van thay tai cho, khong nem
  assert.equal(L.themHangDoi(st, K, k1('A', ['khac']), null), 4)
  // item null / undefined coi nhu '' khi so trung
  L.themHangDoi(st, K, { k: K, token: 't', question_id: 'K4-GOP-Y', value: 'y' }, 'K2-TOP3')
  assert.equal(L.docHangDoi(st, K).length, 4)
})

function boNhoDay() {
  const s = boNho()
  s.day = false
  const set = s.setItem
  s.setItem = (k, v) => {
    if (s.day) { const e = new Error('quota'); e.name = 'QuotaExceededError'; throw e }
    return set(k, v)
  }
  return s
}

test('pha 14: QuotaExceeded GIUA chung roi het -> khong mat cau tra loi, khong 422, khong nem ra ngoai', async () => {
  const st = boNhoDay(), sv = serverGia()
  const loi = []
  const bao = (e) => loi.push(e.name)
  sv.mang = false
  await chonTop3v2(st, sv, ['A', 'B'], bao)       // ghi duoc
  await luu2(st, sv, k1('A'), bao)                // ghi duoc
  st.day = true
  await chonTop3v2(st, sv, ['A', 'D'], bao)       // bo nho day: loc + TOP3 moi khong ghi duoc
  st.day = false                                  // bo nho het day
  await luu2(st, sv, k1('D'), bao)                // nguoi dung tiep tuc tra loi K1|D
  assert.ok(loi.includes('QuotaExceededError'), 'phai bao QuotaExceeded: ' + loi)
  sv.mang = true
  await L.guiHangDoi(st, K, sv.gui)
  assert.deepEqual(sv.top3, ['A', 'D'], 'TOP3 cuoi cung nguoi dung chon bi mat; server co: ' + JSON.stringify(sv.top3))
  assert.ok(!sv.nhan.some((x) => x.startsWith('422')), 'server tu choi: ' + sv.nhan.join(', '))
})

test('pha 15: QuotaExceeded khi luuPhien / themHangDoi nem dung ten loi (App dua vao e.name)', () => {
  const st = boNhoDay()
  st.day = true
  assert.throws(() => L.themHangDoi(st, K, k1('A')), { name: 'QuotaExceededError' })
  assert.throws(() => L.luuPhien(st, K, { token: 'x' }), { name: 'QuotaExceededError' })
  // (coder vong 3) Ban cu doi locHangDoi -> 0 o day, mau thuan voi pha 14: body ghi hong phai duoc GIU (ban tam
  // trong bo nho) chu khong mat. Ban tam van con, bo nho het day thi lan ghi sau ghi lai du.
  assert.ok(L.coBanTam(st, K))
  assert.throws(() => L.locHangDoi(st, K, () => true), { name: 'QuotaExceededError' })
  st.day = false
  assert.equal(L.locHangDoi(st, K, () => true), 1)
  assert.ok(!L.coBanTam(st, K))
  assert.deepEqual(JSON.parse(st.getItem('khaosat:hangdoi:' + K)).map((b) => b.item), ['A'])
  // hang doi trong: removeItem khong nem
  const st2 = boNhoDay()
  st2.day = true
  assert.equal(L.locHangDoi(st2, K, () => true), 0)
})

test('pha 16 (vong 3): bo nho VAN DAY suot, mat mang roi co mang -> gui du, ban tam tu bo, banner tat; dut giua chung giu dung phan con', async () => {
  const st = boNhoDay(), sv = serverGia()
  const loi = []
  const bao = (e) => loi.push(e.name)
  sv.mang = false
  await chonTop3v2(st, sv, ['A', 'B'], bao)       // ghi duoc xuong localStorage
  st.day = true
  await luu2(st, sv, k1('A'), bao)
  await luu2(st, sv, k1('B'), bao)
  assert.ok(L.coBanTam(st, K))
  assert.equal(L.docHangDoi(st, K).length, 3)
  // co mang nhung server chi nhan 2 lan roi dut: con 1, van day -> ban tam giu dung phan con
  sv.mang = true
  let n = 0
  const gui1 = async (b) => (++n > 2 ? { ok: false, status: 0, loiMang: true } : sv.gui(b))
  await assert.rejects(() => L.guiHangDoi(st, K, gui1), { name: 'QuotaExceededError' })
  assert.deepEqual(L.docHangDoi(st, K).map((b) => b.item), ['B'])
  // mang lai, bo nho van day: hang doi rong -> removeItem khong nem -> bo ban tam, localStorage khong con rac cu
  const r = await L.guiHangDoi(st, K, sv.gui)
  assert.equal(r.con, 0)
  assert.ok(!L.coBanTam(st, K), 'banner bo_nho_day phai tat')
  assert.equal(st.getItem('khaosat:hangdoi:' + K), null)
  assert.deepEqual(sv.top3, ['A', 'B'])
  assert.ok(!sv.nhan.some((x) => x.startsWith('422')), sv.nhan.join(','))
  // xoaPhien bo ban tam
  st.day = true
  assert.throws(() => L.themHangDoi(st, K, { k: K, token: 't', question_id: 'K4-GOP-Y', item: '', value: 'x' }, 'K2-TOP3'),
    { name: 'QuotaExceededError' })
  assert.ok(L.coBanTam(st, K))
  L.xoaPhien(st, K)
  assert.ok(!L.coBanTam(st, K))
  assert.deepEqual(L.docHangDoi(st, K), [])
})

// ---------------------------------------------------------------- B49b (tester): chuyen phien cu, localStorage hong
test('B49b pha: getItem nem (SecurityError) -> chuyenPhienCu khong nem, khong chuyen', () => {
  const st = boNho()
  st.getItem = () => { const e = new Error('bi chan'); e.name = 'SecurityError'; throw e }
  assert.equal(L.chuyenPhienCu(st, 'linkCu', 3), false)
})

test('B49b pha: phien cu JSON hong / token rong -> khong chuyen, khong nem', () => {
  const st = boNho()
  st.setItem('khaosat:phien:linkCu', '{hong')
  assert.equal(L.chuyenPhienCu(st, 'linkCu', 3), false)
  st.setItem('khaosat:phien:linkCu', JSON.stringify({ token: '' }))
  assert.equal(L.chuyenPhienCu(st, 'linkCu', 3), false)
  assert.equal(L.docPhien(st, 'r3'), null)
})

test('B49b pha: hang doi cu hong (khong phai mang) -> van chuyen phien, hang doi rong', () => {
  const st = boNho()
  L.luuPhien(st, 'linkCu', { token: 't', lang: 'vi' })
  st.setItem('khaosat:hangdoi:linkCu', '{"a":1}')
  assert.equal(L.chuyenPhienCu(st, 'linkCu', 4), true)
  assert.equal(L.docPhien(st, 'r4').token, 't')
  assert.deepEqual(L.docHangDoi(st, 'r4'), [])
})

test('B49b pha: bo nho day giua chung (ghi phien moi duoc, ghi hang doi moi hong) -> tai lai trang khong mat cau chua gui', () => {
  const m = new Map()
  const mk = () => ({ getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k), m })
  const st = mk()
  L.luuPhien(st, 'linkCu', { token: 'tok', lang: 'vi' })
  L.themHangDoi(st, 'linkCu', { token: 'tok', question_id: 'A', item: '', value: 'rat_can' })
  L.themHangDoi(st, 'linkCu', { token: 'tok', question_id: 'B', item: '', value: 'khong_can' })
  const goc = st.setItem
  st.setItem = (k, v) => {
    if (k.startsWith('khaosat:hangdoi:')) { const e = new Error('day'); e.name = 'QuotaExceededError'; throw e }
    return goc(k, v)
  }
  assert.throws(() => L.chuyenPhienCu(st, 'linkCu', 7))
  // tai lai trang: store moi (ban tam trong bo nho mat), localStorage giu nguyen, bo nho het day
  const st2 = mk()
  L.chuyenPhienCu(st2, 'linkCu', 7)
  const conLai = [...L.docHangDoi(st2, 'r7'), ...L.docHangDoi(st2, 'linkCu')].map((b) => b.question_id).sort()
  // App chi doc hang doi o khoa vong r7
  assert.deepEqual(L.docHangDoi(st2, 'r7').map((b) => b.question_id).sort(), ['A', 'B'],
    'hang doi cu (' + conLai + ') bi bo lai o khoa link_key, App khong bao gio gui')
})

test('B49b pha: roundId 0 / chuoi -> khoa hop le, khong nham voi link_key', () => {
  assert.equal(L.khoaVong(0), 'r0')
  assert.equal(L.khoaVong('7'), L.khoaVong(7))
  const st = boNho()
  L.luuPhien(st, 'linkCu', { token: 't0', lang: 'en' })
  assert.equal(L.chuyenPhienCu(st, 'linkCu', 0), true)
  assert.equal(L.docPhien(st, 'r0').token, 't0')
})

test('B49b pha: boNhaMay — id la, lap, thu tu nguoc', () => {
  const TT = ['TMS', 'DJVN']
  assert.deepEqual(L.boNhaMay(['DJVN', 'TMS'], 'TMS', TT), ['DJVN'])
  assert.deepEqual(L.boNhaMay(['DJVN'], 'TMS', TT), ['TMS', 'DJVN'])
  assert.deepEqual(L.boNhaMay(['XX'], 'TMS', TT), ['TMS'])
  assert.ok(L.boNhaMay(['TMS'], 'DJVN', TT).length <= 2)
})

test('B49b pha: khoaLoi 403 — detail khac / data la chuoi -> loi_link_sai; 429 khong k -> loi_qua_nhanh', () => {
  assert.equal(L.khoaLoi({ status: 403, data: { detail: 'link khao sat sai hoac vong da dong' } }, 'x'), 'loi_link_sai')
  assert.equal(L.khoaLoi({ status: 403, data: 'chua mo vong' }, 'x'), 'loi_link_sai')
  assert.equal(L.khoaLoi({ status: 403, data: { detail: 'vong cua bai da dong' } }, 'x'), 'loi_link_sai')
  assert.equal(L.khoaLoi({ status: 429, data: {} }, 'x'), 'loi_qua_nhanh')
})

// ---------------------------------------------------------------- B49b vong 2 (tester): chuyenPhienCu sau sua d701cd3
function boNhoChung(m) {
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k), m }
}
function napCu(st, tok = 'tok') {
  L.luuPhien(st, 'linkCu', { token: tok, lang: 'vi' })
  L.themHangDoi(st, 'linkCu', { token: tok, question_id: 'A', item: '', value: 'rat_can' })
  L.themHangDoi(st, 'linkCu', { token: tok, question_id: 'B', item: '', value: 'khong_can' })
}
const quota = () => { const e = new Error('day'); e.name = 'QuotaExceededError'; throw e }
const ids = (st, k) => L.docHangDoi(st, k).map((b) => b.question_id + '=' + b.value)

test('B49b v2: day o buoc ghi PHIEN moi -> tai lai chuyen du, hang doi khong trung', () => {
  const m = new Map()
  const st = boNhoChung(m)
  napCu(st)
  const goc = st.setItem
  st.setItem = (k, v) => (k.startsWith('khaosat:phien:') ? quota() : goc(k, v))
  assert.throws(() => L.chuyenPhienCu(st, 'linkCu', 7))
  const st2 = boNhoChung(m)
  assert.equal(L.chuyenPhienCu(st2, 'linkCu', 7), true)
  assert.equal(L.docPhien(st2, 'r7').token, 'tok')
  assert.deepEqual(ids(st2, 'r7'), ['A=rat_can', 'B=khong_can'])
  assert.equal(L.docPhien(st2, 'linkCu'), null)
  assert.deepEqual(L.docHangDoi(st2, 'linkCu'), [])
})

test('B49b v2: day o buoc ghi HANG DOI moi -> khong ghi gi, tai lai chuyen du', () => {
  const m = new Map()
  const st = boNhoChung(m)
  napCu(st)
  const goc = st.setItem
  st.setItem = (k, v) => (k.startsWith('khaosat:hangdoi:') ? quota() : goc(k, v))
  assert.throws(() => L.chuyenPhienCu(st, 'linkCu', 7))
  assert.equal(m.has('khaosat:phien:r7'), false)
  // trong phien nay ban tam van giu hang doi o khoa vong (App gui duoc)
  assert.deepEqual(ids(st, 'r7'), ['A=rat_can', 'B=khong_can'])
  const st2 = boNhoChung(m)
  assert.equal(L.chuyenPhienCu(st2, 'linkCu', 7), true)
  assert.deepEqual(ids(st2, 'r7'), ['A=rat_can', 'B=khong_can'])
})

test('B49b v2: buoc XOA khoa cu nem -> tai lai khong gui lai dap an cu da bi sua', () => {
  const m = new Map()
  const st = boNhoChung(m)
  napCu(st)
  const goc = st.removeItem
  st.removeItem = (k) => (k.startsWith('khaosat:phien:linkCu') ? quota() : goc(k))
  assert.throws(() => L.chuyenPhienCu(st, 'linkCu', 7))
  const st2 = boNhoChung(m)
  // App gui xong hang doi r7 (A, B toi server), roi nguoi dung sua A = co_thi_tot, gui thang thanh cong
  L.locHangDoi(st2, 'r7', () => false)
  assert.deepEqual(ids(st2, 'r7'), [])
  // tai lai trang
  const st3 = boNhoChung(m)
  L.chuyenPhienCu(st3, 'linkCu', 7)
  assert.deepEqual(ids(st3, 'r7'), [], 'hang doi cu gop lai sau khi da gui -> gui lai A=rat_can de len ban sua: ' +
    ids(st3, 'r7'))
})

test('B49b v2: token khac nhau -> khong dung, giu nguyen ca hai', () => {
  const st = boNho()
  napCu(st, 'tokCu')
  L.luuPhien(st, 'r7', { token: 'tokMoi', lang: 'en' })
  L.themHangDoi(st, 'r7', { token: 'tokMoi', question_id: 'C', item: '', value: 'rat_can' })
  for (let i = 0; i < 3; i++) assert.equal(L.chuyenPhienCu(st, 'linkCu', 7), false)
  assert.equal(L.docPhien(st, 'r7').token, 'tokMoi')
  assert.deepEqual(ids(st, 'r7'), ['C=rat_can'])
  assert.equal(L.docPhien(st, 'linkCu').token, 'tokCu')
  assert.deepEqual(ids(st, 'linkCu'), ['A=rat_can', 'B=khong_can'])
})

// Vong cuoi (dieu phoi): khoa vong da co phien cung token -> CHI xoa khoa cu, khong gop hang doi cu (ban cu co
// the da gui / da bi sua). Ca nay truoc doi gop (B="khong_can" tu khoa cu) -> doi ky vong: khoa vong giu nguyen.
test('B49b v2: cung cau o ca hai khoa (cung token) -> giu nguyen khoa vong, khong gop hang doi cu', () => {
  const st = boNho()
  napCu(st)
  L.themHangDoi(st, 'linkCu', { token: 'tok', question_id: 'K1-CACH-LAY', item: 'A', value: ['excel'] })
  L.luuPhien(st, 'r7', { token: 'tok', lang: 'ko' })
  L.themHangDoi(st, 'r7', { token: 'tok', question_id: 'A', value: 'co_thi_tot' })
  L.themHangDoi(st, 'r7', { token: 'tok', question_id: 'K1-CACH-LAY', item: 'A', value: ['mes_tu_xem'] })
  assert.equal(L.chuyenPhienCu(st, 'linkCu', 7), true)
  const l = L.docHangDoi(st, 'r7')
  assert.equal(l.length, 2)
  assert.deepEqual(l.map((b) => L.khoa(b.question_id, b.item) + '=' + JSON.stringify(b.value)).sort(),
    [L.khoa('A') + '="co_thi_tot"', L.khoa('K1-CACH-LAY', 'A') + '=["mes_tu_xem"]'].sort())
  assert.deepEqual(L.docHangDoi(st, 'linkCu'), [])
  assert.equal(L.docPhien(st, 'r7').lang, 'ko')
  assert.equal(L.docPhien(st, 'linkCu'), null)
})

test('B49b v2: goi chuyenPhienCu nhieu lan lien tiep -> chi lan dau true, hang doi khong nhan len', () => {
  const st = boNho()
  napCu(st)
  const kq = []
  for (let i = 0; i < 5; i++) kq.push(L.chuyenPhienCu(st, 'linkCu', 7))
  assert.deepEqual(kq, [true, false, false, false, false])
  assert.deepEqual(ids(st, 'r7'), ['A=rat_can', 'B=khong_can'])
  // cung link cu nhung vong khac (vong cua k doi) -> khong con gi de chuyen
  assert.equal(L.chuyenPhienCu(st, 'linkCu', 8), false)
  assert.equal(L.docPhien(st, 'r8'), null)
})

test('B49b v2: cung token, khoa cu khong hang doi -> xoa khoa cu, khoa vong giu nguyen', () => {
  const st = boNho()
  L.luuPhien(st, 'linkCu', { token: 'tok', lang: 'vi' })
  L.luuPhien(st, 'r7', { token: 'tok', lang: 'en' })
  L.themHangDoi(st, 'r7', { token: 'tok', question_id: 'A', item: '', value: 'rat_can' })
  assert.equal(L.chuyenPhienCu(st, 'linkCu', 7), true)
  assert.equal(L.docPhien(st, 'r7').lang, 'en')
  assert.deepEqual(ids(st, 'r7'), ['A=rat_can'])
  assert.equal(L.docPhien(st, 'linkCu'), null)
})

// ---------------------------------------------------------------- B49b vong 3 (tester): 3d4bb8b
test('B49b v3: day o buoc ghi phien, App gui mot phan hang doi r7, tai lai -> khong mat cau chua gui', () => {
  const m = new Map()
  const st = boNhoChung(m)
  napCu(st)
  const goc = st.setItem
  st.setItem = (k, v) => (k.startsWith('khaosat:phien:') ? quota() : goc(k, v))
  assert.throws(() => L.chuyenPhienCu(st, 'linkCu', 7))
  // trong phien do App da gui A (bo khoi hang doi r7), B con cho
  L.locHangDoi(st, 'r7', (b) => b.question_id !== 'A')
  st.setItem = goc
  const st2 = boNhoChung(m)
  assert.equal(L.chuyenPhienCu(st2, 'linkCu', 7), true)
  const l = ids(st2, 'r7')
  assert.ok(l.includes('B=khong_can'), 'B chua gui bi mat: ' + l)
  // A gui lai cung gia tri, cung token -> upsert vo hai; khong co ban nao khac gia tri cu
  assert.ok(l.every((x) => ['A=rat_can', 'B=khong_can'].includes(x)))
  assert.equal(L.docPhien(st2, 'linkCu'), null)
})

test('B49b v3: cung token, khoa cu co hang doi -> van xoa khoa cu (khong de rac), khoa vong khong doi', () => {
  const st = boNho()
  napCu(st)
  L.luuPhien(st, 'r7', { token: 'tok', lang: 'vi' })
  L.themHangDoi(st, 'r7', { token: 'tok', question_id: 'A', item: '', value: 'co_thi_tot' })
  assert.equal(L.chuyenPhienCu(st, 'linkCu', 7), true)
  assert.deepEqual(ids(st, 'r7'), ['A=co_thi_tot'])
  assert.equal(st.m.has('khaosat:hangdoi:linkCu'), false)
  assert.equal(st.m.has('khaosat:phien:linkCu'), false)
  assert.equal(L.chuyenPhienCu(st, 'linkCu', 7), false)
})

test('B49b v3: phien khoa vong JSON hong -> coi nhu chua co, chuyen phien cu vao (ghi de rac)', () => {
  const st = boNho()
  napCu(st)
  st.setItem('khaosat:phien:r7', '{rac')
  assert.equal(L.chuyenPhienCu(st, 'linkCu', 7), true)
  assert.equal(L.docPhien(st, 'r7').token, 'tok')
  assert.deepEqual(ids(st, 'r7'), ['A=rat_can', 'B=khong_can'])
})

test('B49b v3: khoa cu hang doi rong, khoa vong co hang doi mo coi (khong phien) -> giu hang doi khoa vong', () => {
  const st = boNho()
  L.luuPhien(st, 'linkCu', { token: 'tok', lang: 'vi' })
  L.themHangDoi(st, 'r7', { token: 'tok', question_id: 'A', item: '', value: 'rat_can' })
  assert.equal(L.chuyenPhienCu(st, 'linkCu', 7), true)
  assert.deepEqual(ids(st, 'r7'), ['A=rat_can'])
})
