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
