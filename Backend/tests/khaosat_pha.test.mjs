// Ca pha cua tester cho logic giao dien khao sat B46 / v2 B50 (Frontend/src/khaosat/logic.js).
// Chay: node --test tests/khaosat_pha.test.mjs (tu Backend/) — test_khaosat_ui.py goi file nay.
// Mo phong dung trinh tu App.jsx (traLoi -> sauKhiLuu -> locHangDoi -> luu -> themHangDoi / guiHangDoi) voi server
// gia co luat §9 cua docs/khao-sat-v2.md: rank chi nhan muc nam trong pick_list DA LUU, cau repeat_for chi nhan item
// nam trong rank DA LUU (nguoc lai 422); luu pick_list / rank -> xoa day chuyen dap an phu thuoc khong con hop le.
// v3 (§12, cuoi file): serverV3 them exclusive / rank.min / show_if (422 + xoa day chuyen), bao cau bi tu choi truoc khi nop.
import test from 'node:test'
import assert from 'node:assert/strict'
import * as L from '../../Frontend/src/khaosat/logic.js'

const P = 'B1-CAU-CAN'
const R = 'B2-TOP3'
const T = 'B3-TAN-SUAT'
const Q = [
  { id: 'A1-PHUT-NGAY', block: 'A', type: 'number', text: 'Phút', min: 0, max: 480, step: 5 },
  { id: P, block: 'B', type: 'pick_list', text: 'Chọn', items: ['A', 'B', 'C', 'D', 'E'].map((x) => ({ id: x, label: 'Câu ' + x })) },
  { id: R, block: 'B', type: 'rank', text: 'Xếp', options_from: P, max: 3, options: [] },
  { id: T, block: 'B', type: 'choice', text: '“{item}” — tần suất?', repeat_for: R,
    options: [{ id: 'ngay', label: 'Ngày', value: 22 }, { id: 'tuan', label: 'Tuần', value: 4 }] },
  { id: 'D4-GOP-Y', block: 'D', type: 'text', text: 'Góp ý', required: false, options: [] },
]
const QEN = Q.map((q) => ({ ...q, text: 'EN ' + q.text, items: (q.items || []).map((i) => ({ ...i, label: 'Question ' + i.id })) }))
const CON = L.phuThuoc(Q)
const K = 'link1'

function boNho() {
  const m = new Map()
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k), m }
}

// server gia: luat §9; mang = false -> loi mang. p0: pick_list da luu san (online tu truoc)
function serverGia(p0 = null) {
  const s = { luu: {}, nhan: [], mang: true }
  if (p0) s.luu[L.khoa(P)] = p0
  s.gui = async (b) => {
    if (!s.mang) return { ok: false, status: 0, loiMang: true }
    const key = L.khoa(b.question_id, b.item)
    const pv = s.luu[L.khoa(P)]
    const rv = s.luu[L.khoa(R)]
    const hong = (b.question_id === R && !(Array.isArray(pv) && b.value.length >= 1 && b.value.every((x) => pv.includes(x))))
      || (b.question_id === T && !(Array.isArray(rv) && rv.includes(b.item)))
    if (hong) {
      s.nhan.push('422:' + key)
      return { ok: false, status: 422 }
    }
    s.luu[key] = b.value
    // xoa day chuyen cung giao dich
    const r2 = s.luu[L.khoa(R)]
    if (r2 && !r2.every((x) => (s.luu[L.khoa(P)] || []).includes(x))) delete s.luu[L.khoa(R)]
    for (const k of Object.keys(s.luu)) {
      if (k.startsWith(T + '|') && !(s.luu[L.khoa(R)] || []).includes(k.split('|')[1])) delete s.luu[k]
    }
    s.nhan.push(key)
    return { ok: true, status: 200 }
  }
  return s
}

const nem = (e) => { throw e }

// Dung trinh tu App.jsx luu(): hang doi con -> them roi xa; khong con -> gui thang, loi mang -> them. Moi viec tren
// chuoi luu cua App co catch rieng -> baoLoi.
async function luu(store, sv, body, baoLoi = nem) {
  try {
    if (L.docHangDoi(store, K).length) {
      L.themHangDoi(store, K, body, CON)
      return await L.guiHangDoi(store, K, sv.gui)
    }
    const r = await sv.gui(body)
    if (!r.ok && L.nenGuiLai(r)) L.themHangDoi(store, K, body, CON)
    return { boQua: r.ok || L.nenGuiLai(r) ? [] : [{ body, status: r.status }] }
  } catch (e) {
    baoLoi(e)
  }
}

// Khach gia = App.traLoi: sauKhiLuu (xoa day chuyen o giao dien) -> loc hang doi -> luu
function khach(store, sv, ans = {}) {
  const c = { ans }
  c.traLoi = async (qid, item, value, baoLoi = nem) => {
    const r = L.sauKhiLuu(Q, c.ans, L.khoa(qid, item), value)
    c.ans = r.answers
    if (r.xoa.length) {
      const xoa = new Set(r.xoa)
      try {
        L.locHangDoi(store, K, (b) => !xoa.has(L.khoa(b.question_id, b.item)))
      } catch (e) {
        baoLoi(e)
      }
    }
    return luu(store, sv, { token: 't', question_id: qid, item, value }, baoLoi)
  }
  return c
}

const hd = (st) => L.docHangDoi(st, K).map((b) => L.khoa(b.question_id, b.item))

test('pha 1: mat mang tu pick_list, tra loi rank + lap roi CO MANG -> dung thu tu, khong mat cau nao', async () => {
  const st = boNho(), sv = serverGia()
  const c = khach(st, sv)
  sv.mang = false
  await c.traLoi(P, '', ['A', 'B', 'C'])
  await c.traLoi(R, '', ['B', 'A'])
  await c.traLoi(T, 'B', 'ngay')
  await c.traLoi(T, 'A', 'tuan')
  assert.deepEqual(hd(st), [P + '|', R + '|', T + '|B', T + '|A'])
  sv.mang = true
  const r = await L.guiHangDoi(st, K, sv.gui)
  assert.deepEqual(r, { daGui: 4, con: 0, boQua: [] })
  assert.deepEqual(sv.luu, c.ans)
  assert.equal(st.getItem('khaosat:hangdoi:' + K), null)
})

test('pha 2: mat mang, quay lai DOI rank sau khi da tra loi lap -> khong 422, giu lap cua muc con trong rank', async () => {
  const st = boNho(), sv = serverGia()
  const c = khach(st, sv)
  sv.mang = false
  await c.traLoi(P, '', ['A', 'B', 'C', 'D'])
  await c.traLoi(R, '', ['A', 'B'])
  await c.traLoi(T, 'A', 'ngay')
  await c.traLoi(T, 'B', 'ngay')
  await c.traLoi(R, '', ['A', 'D'])
  assert.ok(!hd(st).includes(T + '|B'), 'lap cua B phai bi bo khoi hang doi: ' + hd(st))
  assert.ok(!(T + '|B' in c.ans))
  await c.traLoi(T, 'D', 'tuan')
  sv.mang = true
  const r = await L.guiHangDoi(st, K, sv.gui)
  assert.deepEqual(r.boQua, [], 'server tu choi: ' + sv.nhan.join(', '))
  assert.equal(sv.luu[T + '|A'], 'ngay', 'dap an lap cua A bi mat')
  assert.deepEqual(sv.luu, c.ans)
})

test('pha 3: pick_list/rank da gui online; mat mang, BO muc khoi pick_list -> rank + lap cu bi bo ca hai phia, 0 lan 422', async () => {
  const st = boNho(), sv = serverGia()
  const c = khach(st, sv)
  await c.traLoi(P, '', ['A', 'B', 'C'])
  await c.traLoi(R, '', ['A', 'B'])
  sv.mang = false
  await c.traLoi(T, 'A', 'ngay')
  await c.traLoi(P, '', ['B', 'C'])            // A khong con -> rank [A,B] khong hop le -> bo rank + lap A
  assert.deepEqual(hd(st), [P + '|'])
  assert.ok(!(R + '|' in c.ans))
  // buoc tinh lai: cau tiep theo la rank (chua tra loi)
  const steps = L.moRong(Q, c.ans)
  assert.equal(steps[steps.findIndex((s) => s.q.id === P) + 1].q.id, R)
  await c.traLoi(R, '', ['C'])
  await c.traLoi(T, 'C', 'tuan')
  sv.mang = true
  const r = await L.guiHangDoi(st, K, sv.gui)
  assert.deepEqual(r.boQua, [], sv.nhan.join(', '))
  assert.deepEqual(sv.luu, c.ans)
})

test('pha 4: rank MOI dua vao muc MOI cua pick_list, ca hai cho gui -> pick_list phai toi server truoc rank', async () => {
  const st = boNho(), sv = serverGia()
  const c = khach(st, sv)
  await c.traLoi(P, '', ['A', 'B'])            // online
  sv.mang = false
  await c.traLoi(R, '', ['A'])
  await c.traLoi(T, 'A', 'ngay')
  await c.traLoi(P, '', ['A', 'B', 'E'])       // them E, rank [A] van hop le -> pick_list chen len truoc rank
  assert.deepEqual(hd(st), [P + '|', R + '|', T + '|A'])
  await c.traLoi(R, '', ['E', 'A'])            // thay tai cho (sau pick_list): rank dua vao E
  await c.traLoi(T, 'E', 'tuan')
  sv.mang = true
  const r = await L.guiHangDoi(st, K, sv.gui)
  assert.deepEqual(r.boQua, [], 'server tu choi: ' + sv.nhan.join(', '))
  assert.deepEqual(sv.luu[L.khoa(R)], ['E', 'A'])
  assert.deepEqual(sv.luu, c.ans)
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
  st.m.clear()
  assert.deepEqual(L.docHangDoi(st, K), [])
  assert.equal(L.themHangDoi(st, K, { question_id: T, item: 'A', value: 'ngay' }, CON), 1)
})

test('pha 6: hang doi la mang nhung phan tu rac ([null], ["x"]) -> them / gop / loc khong nem', () => {
  const st = boNho()
  for (const rac of ['[null]', '["x"]', '[1,{}]']) {
    st.setItem('khaosat:hangdoi:' + K, rac)
    assert.doesNotThrow(() => L.themHangDoi(st, K, { question_id: R, item: '', value: ['A'] }, CON), 'themHangDoi voi ' + rac)
    st.setItem('khaosat:hangdoi:' + K, rac)
    assert.doesNotThrow(() => L.gopHangDoi({}, L.docHangDoi(st, K)), 'gopHangDoi voi ' + rac)
    st.setItem('khaosat:hangdoi:' + K, rac)
    assert.doesNotThrow(() => L.locHangDoi(st, K, (b) => b.question_id !== T), 'locHangDoi voi ' + rac)
  }
})

test('pha 7: doi rank (online) -> buoc tinh lai, khong con item cu, tro toi lap moi', () => {
  const ans = { 'A1-PHUT-NGAY|': 30, [P + '|']: ['A', 'B', 'C', 'D'], [R + '|']: ['A', 'B', 'C'],
    [T + '|A']: 'ngay', [T + '|B']: 'ngay', [T + '|C']: 'ngay' }
  const r = L.sauKhiLuu(Q, ans, R + '|', ['C', 'D'])
  assert.deepEqual(Object.keys(r.answers).filter((x) => x.startsWith(T)).sort(), [T + '|C'])
  const steps = L.moRong(Q, r.answers)
  assert.deepEqual(steps.filter((s) => s.q.id === T).map((s) => s.item), ['C', 'D'])
  assert.equal(steps[L.cauChuaTraLoi(steps, r.answers)].key, T + '|D')
  // pick_list -> rong: bo rank + lap, cau tiep theo sau pick_list la gop y
  const r2 = L.sauKhiLuu(Q, ans, P + '|', [])
  const s2 = L.moRong(Q, r2.answers)
  assert.deepEqual(s2.map((s) => s.q.id), ['A1-PHUT-NGAY', P, 'D4-GOP-Y'])
  assert.deepEqual(r2.xoa.sort(), [R + '|', T + '|A', T + '|B', T + '|C'].sort())
})

test('pha 8: doi ngon ngu giua chung giu dap an + vi tri (ke ca dang o lap co item)', () => {
  const ans = { [P + '|']: ['A', 'B'], [R + '|']: ['B', 'A'], [T + '|B']: 'ngay' }
  const st = L.moRong(Q, ans)
  const i = st.findIndex((s) => s.key === T + '|A')
  const d = L.doiNgonNgu(st, i, QEN, ans)
  assert.equal(d.steps[d.viTri].key, T + '|A')
  assert.equal(d.answers, ans)
  assert.equal(L.thayItem(d.steps[d.viTri].q.text, L.nhanMuc(QEN, d.steps[d.viTri].q, 'A')), 'EN “Question A” — tần suất?')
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

test('pha 10: hopLe bien — text 2000/2001, number bien, rank 0/4, scale ngoai tam, pick_list rong', () => {
  const t = { type: 'text', required: true }, tn = { type: 'text', required: false }
  assert.ok(L.hopLe(t, 'x'.repeat(2000)))
  assert.ok(!L.hopLe(t, 'x'.repeat(2001)))
  assert.ok(!L.hopLe(t, '   \n'))
  assert.ok(L.hopLe(tn, ''))
  assert.ok(!L.hopLe(t, null))
  const n = Q[0]
  assert.ok(L.hopLe(n, 0) && L.hopLe(n, 480) && !L.hopLe(n, 480.01) && !L.hopLe(n, Infinity) && !L.hopLe(n, ''))
  const ds = L.luaChonRank(Q, Q[2], { [P + '|']: ['A', 'B', 'C', 'D'] })
  assert.ok(!L.hopLe(Q[2], [], ds) && !L.hopLe(Q[2], ['A', 'B', 'C', 'D'], ds) && L.hopLe(Q[2], ['A'], ds))
  assert.ok(!L.hopLe(Q[2], ['E'], ds), 'E khong nam trong pick_list da chon')
  const s = { type: 'scale', min: 1, max: 5 }
  assert.ok(!L.hopLe(s, 0) && !L.hopLe(s, 6) && !L.hopLe(s, 2.5) && !L.hopLe(s, '3') && L.hopLe(s, 5))
  assert.ok(L.hopLe(Q[1], []) && !L.hopLe(Q[1], ['Z']) && !L.hopLe(Q[1], 'A'))
  const c = { type: 'choice', options: [{ id: 'a' }] }
  assert.ok(!L.hopLe(c, 'b') && L.hopLe(c, 'a') && !L.hopLe({ type: 'choice' }, 'a'))
  assert.ok(!L.hopLe({ type: 'multi', options: [{ id: 'a' }] }, []))
  // kep so: go tay ngoai tam -> kep, nut -/+ khong vuot bien
  assert.equal(L.kepSo(L.docSo('9999'), n), 480)
  assert.equal(L.buocSo(480, n, 1), 480)
  assert.equal(L.buocSo(0, n, -1), 0)
  let v = ['A', 'B', 'C']
  assert.deepEqual(L.batTat(v, 'D', 3), v)
  assert.deepEqual(L.batTat(v, 'B', 3), ['A', 'C'])
  assert.deepEqual(L.batTat(null, 'A', 3), ['A'])
})

test('pha 11: tien do — so_giay 0 / am, bang cau trong khong NaN; buoc giu cho khong bao gio xong', () => {
  const st = L.moRong(Q, {})
  for (const g of [0, -10, undefined, NaN]) {
    const td = L.tienDo(st, {}, g)
    assert.ok(Number.isFinite(td.phut), 'phut=' + td.phut + ' voi so_giay=' + g)
  }
  const tr = L.tienDo([], {}, 100)
  assert.deepEqual([tr.tong, tr.phut, tr.phanTram], [0, 0, 100])
  assert.equal(L.cauChuaTraLoi([], {}), 0)
  assert.ok(!L.daTraLoi({ key: T + '|?0', cho: true }, { [T + '|?0']: 1 }))
  assert.deepEqual(L.tienDoKhoi([], {}, [{ id: 'A' }], 0).map((k) => [k.tong, k.trangThai, k.phanTram]), [[0, 'xong', 100]])
})

test('pha 12: rank da gui online, mat mang, DOI rank HAI LAN lien tiep -> rank luon dung truoc moi lap, 0 lan 422', async () => {
  const st = boNho(), sv = serverGia(['A', 'B', 'C', 'D'])
  const c = khach(st, sv, { [P + '|']: ['A', 'B', 'C', 'D'] })
  await c.traLoi(R, '', ['A', 'B', 'C'])       // online: gui thang
  sv.mang = false
  await c.traLoi(T, 'A', 'ngay')
  await c.traLoi(T, 'B', 'ngay')
  await c.traLoi(R, '', ['B', 'D'])            // lan doi 1: bo A, C; them D
  await c.traLoi(T, 'D', 'ngay')
  await c.traLoi(R, '', ['D', 'A'])            // lan doi 2: bo B; A quay lai
  await c.traLoi(T, 'A', 'tuan')
  const h = hd(st)
  assert.equal(h.filter((x) => x === R + '|').length, 1, 'chi 1 ban rank: ' + h)
  assert.equal(h[0], R + '|', 'rank phai dau hang doi: ' + h)
  sv.mang = true
  const r = await L.guiHangDoi(st, K, sv.gui)
  assert.deepEqual(r.boQua, [], 'server tu choi: ' + sv.nhan.join(', '))
  assert.deepEqual(sv.luu[L.khoa(R)], ['D', 'A'])
  assert.deepEqual(Object.keys(sv.luu).filter((x) => x.startsWith(T)).sort(), [T + '|A', T + '|D'])
  assert.equal(sv.luu[T + '|A'], 'tuan', 'lap A phai la ban moi nhat')
  assert.deepEqual(sv.luu, c.ans)
})

test('pha 13: rank chua co trong hang doi nhung co lap cu va lap moi xen ke -> rank chen truoc lap dau tien', () => {
  const st = boNho()
  const b = (qid, item, value) => ({ token: 't', question_id: qid, item, value })
  L.themHangDoi(st, K, b(T, 'A', 'ngay'), CON)
  L.themHangDoi(st, K, b('D4-GOP-Y', '', 'x'), CON)
  L.themHangDoi(st, K, b(R, '', ['A', 'B']), CON)
  L.themHangDoi(st, K, b(T, 'B', 'ngay'), CON)
  L.themHangDoi(st, K, b(R, '', ['B', 'A']), CON)
  const l = L.docHangDoi(st, K)
  assert.deepEqual(l.map((x) => L.khoa(x.question_id, x.item)), [R + '|', T + '|A', 'D4-GOP-Y|', T + '|B'])
  assert.deepEqual(l[0].value, ['B', 'A'])
  // khong conCua -> van thay tai cho, khong nem
  assert.equal(L.themHangDoi(st, K, b(T, 'A', 'tuan'), null), 4)
  // item thieu coi nhu '' khi so trung
  L.themHangDoi(st, K, { token: 't', question_id: 'D4-GOP-Y', value: 'y' }, CON)
  assert.equal(L.docHangDoi(st, K).length, 4)
  // pick_list chen truoc ca rank
  L.themHangDoi(st, K, b(P, '', ['A', 'B']), CON)
  assert.equal(L.docHangDoi(st, K)[0].question_id, P)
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
  const st = boNhoDay(), sv = serverGia(['A', 'B', 'C', 'D'])
  const c = khach(st, sv, { [P + '|']: ['A', 'B', 'C', 'D'] })
  const loi = []
  const bao = (e) => loi.push(e.name)
  sv.mang = false
  await c.traLoi(R, '', ['A', 'B'], bao)       // ghi duoc
  await c.traLoi(T, 'A', 'ngay', bao)          // ghi duoc
  st.day = true
  await c.traLoi(R, '', ['A', 'D'], bao)       // bo nho day: loc + rank moi khong ghi duoc (ban tam giu)
  st.day = false
  await c.traLoi(T, 'D', 'tuan', bao)
  assert.ok(loi.includes('QuotaExceededError'), 'phai bao QuotaExceeded: ' + loi)
  sv.mang = true
  await L.guiHangDoi(st, K, sv.gui)
  assert.deepEqual(sv.luu[L.khoa(R)], ['A', 'D'], 'rank cuoi cung nguoi dung chon bi mat')
  assert.ok(!sv.nhan.some((x) => x.startsWith('422')), 'server tu choi: ' + sv.nhan.join(', '))
  assert.deepEqual(sv.luu, c.ans)
})

test('pha 15: QuotaExceeded khi luuPhien / themHangDoi nem dung ten loi (App dua vao e.name)', () => {
  const st = boNhoDay()
  st.day = true
  assert.throws(() => L.themHangDoi(st, K, { question_id: T, item: 'A', value: 'ngay' }, CON), { name: 'QuotaExceededError' })
  assert.throws(() => L.luuPhien(st, K, { token: 'x' }), { name: 'QuotaExceededError' })
  // body ghi hong duoc GIU (ban tam trong bo nho); bo nho het day thi lan ghi sau ghi lai du
  assert.ok(L.coBanTam(st, K))
  assert.throws(() => L.locHangDoi(st, K, () => true), { name: 'QuotaExceededError' })
  st.day = false
  assert.equal(L.locHangDoi(st, K, () => true), 1)
  assert.ok(!L.coBanTam(st, K))
  assert.deepEqual(JSON.parse(st.getItem('khaosat:hangdoi:' + K)).map((b) => b.item), ['A'])
  const st2 = boNhoDay()
  st2.day = true
  assert.equal(L.locHangDoi(st2, K, () => true), 0)
})

test('pha 16: bo nho VAN DAY suot, mat mang roi co mang -> gui du, ban tam tu bo; dut giua chung giu dung phan con', async () => {
  const st = boNhoDay(), sv = serverGia(['A', 'B', 'C'])
  const c = khach(st, sv, { [P + '|']: ['A', 'B', 'C'] })
  const loi = []
  const bao = (e) => loi.push(e.name)
  sv.mang = false
  await c.traLoi(R, '', ['A', 'B'], bao)       // ghi duoc xuong localStorage
  st.day = true
  await c.traLoi(T, 'A', 'ngay', bao)
  await c.traLoi(T, 'B', 'ngay', bao)
  assert.ok(L.coBanTam(st, K))
  assert.equal(L.docHangDoi(st, K).length, 3)
  sv.mang = true
  let n = 0
  const gui1 = async (b) => (++n > 2 ? { ok: false, status: 0, loiMang: true } : sv.gui(b))
  await assert.rejects(() => L.guiHangDoi(st, K, gui1), { name: 'QuotaExceededError' })
  assert.deepEqual(L.docHangDoi(st, K).map((b) => b.item), ['B'])
  const r = await L.guiHangDoi(st, K, sv.gui)
  assert.equal(r.con, 0)
  assert.ok(!L.coBanTam(st, K), 'banner bo_nho_day phai tat')
  assert.equal(st.getItem('khaosat:hangdoi:' + K), null)
  assert.deepEqual(sv.luu[L.khoa(R)], ['A', 'B'])
  assert.ok(!sv.nhan.some((x) => x.startsWith('422')), sv.nhan.join(','))
  st.day = true
  assert.throws(() => L.themHangDoi(st, K, { token: 't', question_id: 'D4-GOP-Y', item: '', value: 'x' }, CON),
    { name: 'QuotaExceededError' })
  assert.ok(L.coBanTam(st, K))
  L.xoaPhien(st, K)
  assert.ok(!L.coBanTam(st, K))
  assert.deepEqual(L.docHangDoi(st, K), [])
})

test('pha 17: mat mang, pick_list sua thanh RONG sau khi da xep + tra loi lap -> hang doi chi con pick_list, server bo day chuyen', async () => {
  const st = boNho(), sv = serverGia()
  const c = khach(st, sv)
  await c.traLoi(P, '', ['A', 'B'])
  await c.traLoi(R, '', ['B'])
  sv.mang = false
  await c.traLoi(T, 'B', 'ngay')
  await c.traLoi(P, '', [])
  assert.deepEqual(hd(st), [P + '|'])
  assert.deepEqual(L.moRong(Q, c.ans).map((s) => s.q.id), ['A1-PHUT-NGAY', P, 'D4-GOP-Y'])
  sv.mang = true
  const r = await L.guiHangDoi(st, K, sv.gui)
  assert.deepEqual(r.boQua, [])
  assert.deepEqual(sv.luu, { [P + '|']: [] })
  assert.deepEqual(sv.luu, c.ans)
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

// ---------------------------------------------------------------- B50b (§10): nop bai, 409 sau nop, submitted_at
// Server gia theo §10.2 boc serverGia: POST /nop (goi lai giu submitted_at cu, tra "thieu"), POST /tra-loi sau nop ->
// 409, GET /tra-loi co submitted_at.
function serverNop(p0 = null, batBuoc = ['A1-PHUT-NGAY']) {
  const s = serverGia(p0)
  s.submitted_at = null
  s.goiNop = 0
  const guiGoc = s.gui
  s.gui = async (b) => {
    if (!s.mang) return { ok: false, status: 0, loiMang: true }
    if (s.submitted_at) {
      s.nhan.push('409:' + L.khoa(b.question_id, b.item))
      return { ok: false, status: 409, data: { detail: 'da nop' } }
    }
    return guiGoc(b)
  }
  s.nop = async () => {
    if (!s.mang) return { ok: false, status: 0, loiMang: true }
    s.goiNop++
    if (!s.submitted_at) s.submitted_at = '2026-09-30T08:0' + s.goiNop + ':00+00:00'
    return { ok: true, status: 200, data: { ok: true, submitted_at: s.submitted_at,
      thieu: batBuoc.filter((id) => !(L.khoa(id) in s.luu)) } }
  }
  s.traLoiGet = () => ({ ok: true, status: 200, data: { answers: Object.keys(s.luu).map((k) => ({
    question_id: k.split('|')[0], item: k.split('|')[1], value: s.luu[k] })), submitted_at: s.submitted_at } })
  return s
}

test('B50b pha 1: mat mang luc bam Gui -> KHONG goi /nop, bao so cau chua gui; co mang -> gui het roi moi nop', async () => {
  const st = boNho(), sv = serverNop()
  const c = khach(st, sv)
  await c.traLoi('A1-PHUT-NGAY', '', 30)
  sv.mang = false
  await c.traLoi(P, '', ['A', 'B'])
  await c.traLoi(R, '', ['B'])
  await c.traLoi(T, 'B', 'ngay')
  const r1 = await L.nopBai(st, K, sv.gui, sv.nop)
  assert.deepEqual(r1, { chuaGui: 3 })
  assert.equal(sv.goiNop, 0, 'khong duoc nop khi con cau chua gui')
  sv.mang = true
  const r2 = await L.nopBai(st, K, sv.gui, sv.nop)
  assert.equal(r2.daNop, true)
  assert.equal(r2.submitted_at, sv.submitted_at)
  assert.deepEqual(r2.thieu, [])
  assert.deepEqual(sv.luu, c.ans, 'nop truoc khi server co du cau tra loi')
  assert.deepEqual(L.docHangDoi(st, K), [])
  assert.ok(!sv.nhan.some((x) => x.startsWith('422')), sv.nhan.join(','))
})

test('B50b pha 2: sau khi nop — POST /tra-loi tra 409 (App coi nhu da nop), goi /nop lai giu gio cu, mo lai link -> Cam on', async () => {
  const st = boNho(), sv = serverNop()
  const c = khach(st, sv)
  await c.traLoi('A1-PHUT-NGAY', '', 30)
  const r = await L.nopBai(st, K, sv.gui, sv.nop)
  const gio = r.submitted_at
  assert.ok(gio)
  // tab khac van mo bai cu, sua mot cau -> 409, khong vao hang doi gui lai
  const kq = await luu(st, sv, { token: 't', question_id: 'A1-PHUT-NGAY', item: '', value: 45 })
  assert.equal(kq.boQua[0].status, 409)
  assert.ok(L.laDaNop(kq.boQua[0]))
  assert.deepEqual(L.docHangDoi(st, K), [], '409 khong duoc vao hang doi gui lai')
  assert.equal(sv.luu[L.khoa('A1-PHUT-NGAY')], 30, 'bai da nop bi sua')
  // bam Gui lan nua (tab cu) -> van gio cu
  const r2 = await L.nopBai(st, K, sv.gui, sv.nop)
  assert.equal(r2.submitted_at, gio)
  // mo lai link: GET /tra-loi co submitted_at -> man Cam on, gio doc duoc
  const b = sv.traLoiGet()
  assert.equal(L.manMoDau({ product_default: 'chat_ai' }, b.data), 'cam-on')
  assert.ok(L.gioNop(b.data.submitted_at, 'vi'))
})

test('B50b pha 3: tab khac da nop, tab nay con hang doi -> 409 trong hang doi: coi nhu da nop, khong goi /nop, hang doi rong', async () => {
  const st = boNho(), sv = serverNop()
  const c = khach(st, sv)
  await c.traLoi('A1-PHUT-NGAY', '', 30)
  sv.mang = false
  await c.traLoi('D4-GOP-Y', '', 'tab nay')
  sv.mang = true
  await sv.nop()                               // tab khac nop truoc
  const n = sv.goiNop
  const r = await L.nopBai(st, K, sv.gui, sv.nop)
  assert.equal(r.daNop, true)
  assert.equal(sv.goiNop, n, 'khong goi /nop lan nua')
  assert.deepEqual(L.docHangDoi(st, K), [])
  // chua biet gio -> App hoi GET /tra-loi
  assert.equal(r.submitted_at, null)
  assert.ok(sv.traLoiGet().data.submitted_at)
})

test('B50b pha 4: nop khi thieu cau bat buoc -> server van nhan, tra "thieu" (giao dien da canh bao o man xac nhan)', async () => {
  const st = boNho(), sv = serverNop(null, ['A1-PHUT-NGAY', P])
  const c = khach(st, sv)
  await c.traLoi(P, '', [])
  const steps = L.moRong(Q, c.ans)
  assert.deepEqual(L.thieuBatBuoc(steps, c.ans).map((x) => x.q.id), ['A1-PHUT-NGAY'])
  const r = await L.nopBai(st, K, sv.gui, sv.nop)
  assert.deepEqual(r.thieu, ['A1-PHUT-NGAY'])
})

test('B50b pha 5: xem lai bai du bang nut Tiep khong gui gi len server (cau tu sang), du A->B->D, Quay lai qua ranh gioi', async () => {
  const st = boNho(), sv = serverNop()
  const c = khach(st, sv)
  await c.traLoi('A1-PHUT-NGAY', '', 30)
  await c.traLoi(P, '', ['A', 'B'])
  await c.traLoi(R, '', ['B', 'A'])
  await c.traLoi(T, 'B', 'ngay')
  await c.traLoi(T, 'A', 'tuan')
  await c.traLoi('D4-GOP-Y', '', '')
  const steps = L.moRong(Q, c.ans)
  assert.equal(L.cauChuaTraLoi(steps, c.ans), steps.length)
  const daNhan = sv.nhan.length
  let v = 0
  const khoi = []
  for (let i = 0; i < 50 && v < steps.length; i++) {
    const s = steps[v]
    khoi.push(s.q.block)
    assert.ok(L.coNutTiep(s.q, c.ans[s.key]), 'ket o ' + s.key)
    if (L.tuDongSang(s.q)) v = L.buocSau(steps, v).viTri
    else v += 1
  }
  assert.equal(v, steps.length)
  assert.deepEqual([...new Set(khoi)], ['A', 'B', 'D'])
  // choice (lap B3) khong gui lai; cau khong tu sang App gui lai cung gia tri (upsert vo hai) — o day khong gui gi
  assert.equal(sv.nhan.length, daNhan)
  const dauD = steps.findIndex((s) => s.q.block === 'D')
  assert.equal(steps[L.buocTruoc(dauD)].key, T + '|A')
})

// B50c (§11.2): /danh-muc la co the den tu ban API cu (khong gioi_thieu) hoac YAML sua tay lot -> giao dien phai chon
// dung gioi_thieu / intro, khong nem, khong bien chu thanh HTML
function gtDu(ten) {
  const m = (n) => Array.from({ length: n }, (_, i) => ({ icon: 'tim', tieu_de: 't' + i, chu: ten + i }))
  return { nhan: 'N', tieu_de: 'T ' + ten, phu_de: 'P', thoi_gian_nhan: 'TG', thoi_gian: '6', so_phan: '4', cau_mau: 'Q',
    cta_tieu_de: 'C', cta_chu: 'c', cta_nut: 'Go ' + ten,
    the: [{ so: '01', tinh_nang: m(5) }, { so: '02', chu_de: m(4) }, { so: '03', buoc: ['a', 'b', 'c', 'd'], cach_lam: ['1', '2', '3', '4'] },
      { so: '04', muc: m(4) }] }
}

test('pha B50c: chon gioi_thieu hay intro', () => {
  // ban API cu: chi intro -> null (App ve intro); ca hai -> gioi_thieu
  assert.equal(L.gioiThieuTrang({ intro: { vi: '## Sun' } }, 'vi'), null)
  assert.equal(L.gioiThieuTrang({ intro: { vi: '## Sun' }, gioi_thieu: { vi: gtDu('vi') } }, 'vi').cta_nut, 'Go vi')
  // gioi_thieu: null (YAML khong co khoi) -> intro
  assert.equal(L.gioiThieuTrang({ intro: { vi: 'x' }, gioi_thieu: null }, 'en'), null)
  // lang la / thieu -> vi; ca vi cung thieu -> null
  assert.equal(L.gioiThieuTrang({ gioi_thieu: { vi: gtDu('vi'), en: gtDu('en') } }, 'fr').cta_nut, 'Go vi')
  assert.equal(L.gioiThieuTrang({ gioi_thieu: { en: gtDu('en') } }, 'ko'), null)
  // ban en hong (the khong du 4) -> roi ve vi chu khong ve trang nua voi
  assert.equal(L.gioiThieuTrang({ gioi_thieu: { vi: gtDu('vi'), en: 'hong' } }, 'en').cta_nut, 'Go vi')
  // gia mang: {length: 4} khong phai mang
  assert.equal(L.gioiThieuTrang({ gioi_thieu: { vi: { ...gtDu('vi'), the: { length: 4 } } } }, 'vi'), null)
  // khoa __proto__ / constructor khong lam vo
  const dm = JSON.parse('{"gioi_thieu": {"__proto__": {"x": 1}, "vi": ' + JSON.stringify(gtDu('vi')) + '}}')
  assert.equal(L.gioiThieuTrang(dm, '__proto__').cta_nut, 'Go vi')
  assert.equal(L.gioiThieuTrang(dm, 'constructor').cta_nut, 'Go vi')
  // chu co the HTML van la chu (App ve qua ChuDam, khong innerHTML)
  const html = gtDu('vi')
  html.tieu_de = '<img src=x onerror=alert(1)>'
  assert.equal(L.gioiThieuTrang({ gioi_thieu: { vi: html } }, 'vi').tieu_de, '<img src=x onerror=alert(1)>')
  // so / bool / object trong o chuoi -> chuoi, khong nem
  const la = gtDu('vi')
  la.cta_nut = 5
  la.phu_de = { a: 1 }
  const g = L.gioiThieuTrang({ gioi_thieu: { vi: la } }, 'vi')
  assert.equal(g.cta_nut, '5')
  assert.equal(typeof g.phu_de, 'string')
})

// ================================================================ v3 (§12): server gia theo hop dong moi
// POST /tra-loi 422 khi: multi co option exclusive cung lua chon khac; rank thieu so voi min(min, so lua chon);
// tra loi cau show_if dang an. Luu xong xoa day chuyen: rank ngoai pick_list, repeat_for ngoai rank, cau show_if sai.
// /nop: thieu khong tinh cau show_if dang an. Khach gia lam dung trinh tu App.traLoi / luu / nop.
const THANG4 = ['rat_can', 'can', 'khong_quan_trong', 'khong_can'].map((id) => ({ id, label: id }))
const Q3 = [
  { id: 'A1-PHUT-NGAY', block: 'A', type: 'number', text: 'A1', min: 0, max: 480 },
  { id: P, block: 'B', type: 'pick_list', text: 'B1', required: false, items: ['A', 'B', 'C', 'D'].map((x) => ({ id: x, label: 'Câu ' + x })) },
  { id: R, block: 'B', type: 'rank', text: 'B2', options_from: P, max: 3, min: 3, options: [] },
  { id: 'B6-TRA-LOI', block: 'B', type: 'multi', text: '“{item}”?', repeat_for: R,
    options: ['so', 'bieu_do', 'link'].map((id) => ({ id, label: id })) },
  { id: 'C5-HINH-THUC-NGUON', block: 'C', type: 'multi', text: 'C5',
    options: [{ id: 'link', label: 'link' }, { id: 'bang', label: 'bang' }, { id: 'khong_can', label: 'Không cần', exclusive: true }] },
  { id: 'C8-CANH-BAO', block: 'C', type: 'choice', text: 'C8', options: THANG4 },
  { id: 'C9-LOAI-CANH-BAO', block: 'C', type: 'multi', text: 'C9', options: [{ id: 'dt', label: 'dt' }, { id: 'sl', label: 'sl' }],
    show_if: { question: 'C8-CANH-BAO', in: ['rat_can', 'can'] } },
  { id: 'D4-GOP-Y', block: 'D', type: 'text', text: 'D4', required: false },
]
const CON3 = L.phuThuoc(Q3)
const tim3 = (id) => Q3.find((x) => x.id === id)

function serverV3() {
  const s = { luu: {}, nhan: [], mang: true, submitted_at: null, goiNop: 0 }
  const dk = (q) => !q.show_if || L.dieuKienDung(q.show_if, s.luu)
  s.gui = async (b) => {
    if (!s.mang) return { ok: false, status: 0, loiMang: true }
    const key = L.khoa(b.question_id, b.item)
    if (s.submitted_at) return { ok: false, status: 409 }
    const q = tim3(b.question_id)
    let hong = !q || !dk(q)
    if (!hong && q.type === 'multi') {
      const rieng = q.options.filter((o) => o.exclusive).map((o) => o.id)
      hong = !Array.isArray(b.value) || !b.value.length || (b.value.length > 1 && b.value.some((x) => rieng.includes(x)))
    }
    if (!hong && q.type === 'rank') {
      const pv = s.luu[L.khoa(P)] || []
      hong = !Array.isArray(b.value) || !b.value.every((x) => pv.includes(x)) || b.value.length > q.max
        || b.value.length < Math.max(1, Math.min(q.min, pv.length))
    }
    if (!hong && q.repeat_for) hong = !(s.luu[L.khoa(R)] || []).includes(b.item)
    if (hong) {
      s.nhan.push('422:' + key)
      return { ok: false, status: 422 }
    }
    s.luu[key] = b.value
    let doi = true
    while (doi) {
      doi = false
      for (const k of Object.keys(s.luu)) {
        const [qid, item] = k.split('|')
        const x = tim3(qid)
        const pv = s.luu[L.khoa(P)] || []
        const bo = !dk(x) || (qid === R && !s.luu[k].every((y) => pv.includes(y)))
          || (x.repeat_for && !(s.luu[L.khoa(R)] || []).includes(item))
        if (bo) {
          delete s.luu[k]
          doi = true
        }
      }
    }
    s.nhan.push(key)
    return { ok: true, status: 200 }
  }
  s.nop = async () => {
    s.goiNop++
    if (!s.submitted_at) s.submitted_at = '2026-10-02T08:00:00+00:00'
    const thieu = Q3.filter((q) => q.required !== false && !q.repeat_for && q.type !== 'rank' && dk(q)
      && !(L.khoa(q.id) in s.luu)).map((q) => q.id)
    return { ok: true, status: 200, data: { submitted_at: s.submitted_at, thieu } }
  }
  return s
}

// Khach gia v3 = App: traLoi (bo tu choi cu cua khoa nay, sauKhiLuu, loc hang doi, luu) + tuChoi nhu state App
function khach3(store, sv) {
  const c = { ans: {}, tuChoi: [] }
  const ghi = (boQua) => { c.tuChoi = L.themTuChoi(c.tuChoi, boQua) }
  c.traLoi = async (qid, item, value) => {
    const key = L.khoa(qid, item)
    c.tuChoi = L.boTuChoi(c.tuChoi, key)
    const r = L.sauKhiLuu(Q3, c.ans, key, value)
    c.ans = r.answers
    if (r.xoa.length) {
      const xoa = new Set(r.xoa)
      L.locHangDoi(store, K, (b) => !xoa.has(L.khoa(b.question_id, b.item)))
    }
    const body = { token: 't', question_id: qid, item, value }
    if (L.docHangDoi(store, K).length) {
      L.themHangDoi(store, K, body, CON3)
      ghi((await L.guiHangDoi(store, K, sv.gui)).boQua)
      return
    }
    const g = await sv.gui(body)
    if (!g.ok && L.nenGuiLai(g)) L.themHangDoi(store, K, body, CON3)
    else if (!g.ok) ghi([{ body, status: g.status }])
  }
  c.steps = () => L.moRong(Q3, c.ans)
  c.nop = (vanGui = false) => L.nopBai(store, K, sv.gui, sv.nop, { tuChoi: L.tuChoiCon(c.tuChoi, c.steps()), vanGui })
  return c
}

test('pha v3-1: exclusive — giao dien khong bao gio gui "Khong can" kem lua chon khac; body cu sai -> 422 bi bao truoc khi nop', async () => {
  const st = boNho(), sv = serverV3()
  const c = khach3(st, sv)
  const o = tim3('C5-HINH-THUC-NGUON').options
  // moi chuoi cham bat ky (3 lua chon, 6 lan cham) -> gia tri giao dien luon duoc server nhan
  const ids = o.map((x) => x.id)
  for (let m = 0; m < 3 ** 6; m++) {
    let v = []
    for (let i = 0, x = m; i < 6; i++, x = Math.floor(x / 3)) v = L.chonNhieu(o, v, ids[x % 3])
    if (v.length) assert.equal(L.hopLe(tim3('C5-HINH-THUC-NGUON'), v), true, String(v))
  }
  await c.traLoi('C5-HINH-THUC-NGUON', '', L.chonNhieu(o, ['link', 'bang'], 'khong_can'))
  assert.deepEqual(sv.luu['C5-HINH-THUC-NGUON|'], ['khong_can'])
  // ban giao dien cu / localStorage sua tay de lai body sai trong hang doi -> 422 khi xa hang doi luc bam Gui
  L.themHangDoi(st, K, { token: 't', question_id: 'C5-HINH-THUC-NGUON', item: '', value: ['khong_can', 'link'] })
  const r = await c.nop()
  assert.deepEqual(r.tuChoi.map((x) => x.key), ['C5-HINH-THUC-NGUON|'])
  assert.equal(sv.goiNop, 0, 'khong nop im lang khi co cau bi tu choi')
  c.tuChoi = r.tuChoi
  // tra loi lai -> het tu choi -> nop duoc
  await c.traLoi('C5-HINH-THUC-NGUON', '', ['link'])
  assert.deepEqual(L.tuChoiCon(c.tuChoi, c.steps()), [])
  assert.equal((await c.nop()).daNop, true)
})

test('pha v3-2: show_if — C9 tra loi online, mat mang doi C8 sang "khong can" -> C9 bo ca hai phia, 0 lan 422', async () => {
  const st = boNho(), sv = serverV3()
  const c = khach3(st, sv)
  await c.traLoi('C8-CANH-BAO', '', 'rat_can')
  await c.traLoi('C9-LOAI-CANH-BAO', '', ['dt'])
  assert.deepEqual(sv.luu['C9-LOAI-CANH-BAO|'], ['dt'])
  sv.mang = false
  await c.traLoi('C8-CANH-BAO', '', 'khong_can')
  assert.ok(!('C9-LOAI-CANH-BAO|' in c.ans))
  assert.ok(!c.steps().some((s) => s.q.id === 'C9-LOAI-CANH-BAO'), 'C9 roi khoi danh sach buoc')
  sv.mang = true
  const r = await L.guiHangDoi(st, K, sv.gui)
  assert.deepEqual(r.boQua, [])
  assert.deepEqual(sv.luu, c.ans, 'server xoa day chuyen C9 giong giao dien')
  assert.ok(!sv.nhan.some((x) => x.startsWith('422')), sv.nhan.join(','))
})

test('pha v3-3: show_if — mat mang tu dau, C8 -> C9 -> doi C8 (van dung) -> hang doi C8 truoc C9, server nhan het', async () => {
  const st = boNho(), sv = serverV3()
  const c = khach3(st, sv)
  sv.mang = false
  await c.traLoi('C8-CANH-BAO', '', 'khong_can')
  await c.traLoi('C8-CANH-BAO', '', 'rat_can')
  await c.traLoi('C9-LOAI-CANH-BAO', '', ['sl'])
  await c.traLoi('C8-CANH-BAO', '', 'can')
  assert.deepEqual(hd(st), ['C8-CANH-BAO|', 'C9-LOAI-CANH-BAO|'])
  sv.mang = true
  assert.deepEqual((await L.guiHangDoi(st, K, sv.gui)).boQua, [])
  assert.deepEqual(sv.luu, c.ans)
  // C8 -> "khong can" roi lai "can": C9 da bi xoa, phai tra loi lai (buoc C9 trong) — khong tu khoi phuc
  await c.traLoi('C8-CANH-BAO', '', 'khong_can')
  await c.traLoi('C8-CANH-BAO', '', 'can')
  const s9 = c.steps().find((s) => s.q.id === 'C9-LOAI-CANH-BAO')
  assert.ok(s9 && !L.daTraLoi(s9, c.ans))
  assert.ok(!('C9-LOAI-CANH-BAO|' in sv.luu))
  // tra loi cau dang an (body truc tiep) -> 422
  await c.traLoi('C8-CANH-BAO', '', 'khong_quan_trong')
  assert.equal((await sv.gui({ token: 't', question_id: 'C9-LOAI-CANH-BAO', item: '', value: ['dt'] })).status, 422)
})

test('pha v3-4: rank.min — nut Tiep cua giao dien (hopLe) bat dung khi server nhan, moi so cau giu lai 1..4', async () => {
  const tat = ['A', 'B', 'C', 'D']
  for (let n = 1; n <= 4; n++) {
    const sv = serverV3()
    const giu = tat.slice(0, n)
    await sv.gui({ token: 't', question_id: P, item: '', value: giu })
    const ds = L.luaChonRank(Q3, tim3(R), { [L.khoa(P)]: giu })
    for (let k = 1; k <= n; k++) {
      const v = giu.slice(0, k)
      const ui = L.hopLe(tim3(R), v, ds)
      const r = await sv.gui({ token: 't', question_id: R, item: '', value: v })
      assert.equal(ui, r.ok, `giu ${n}, xep ${k}: giao dien ${ui} / server ${r.status}`)
      assert.equal(ui, k >= Math.min(3, n) && k <= 3)
    }
  }
})

test('pha v3-5: /nop thieu khong tinh C9 dang an; giao dien (thieuBatBuoc) khop server', async () => {
  const st = boNho(), sv = serverV3()
  const c = khach3(st, sv)
  await c.traLoi('A1-PHUT-NGAY', '', 10)
  await c.traLoi(P, '', [])
  await c.traLoi('C5-HINH-THUC-NGUON', '', ['link'])
  await c.traLoi('C8-CANH-BAO', '', 'khong_can')
  assert.deepEqual(L.thieuBatBuoc(c.steps(), c.ans), [])
  await c.traLoi('C8-CANH-BAO', '', 'rat_can')
  assert.deepEqual(L.thieuBatBuoc(c.steps(), c.ans).map((x) => x.q.id), ['C9-LOAI-CANH-BAO'])
  await c.traLoi('C8-CANH-BAO', '', 'khong_quan_trong')
  const r = await c.nop()
  assert.deepEqual(r.thieu, [])
})

test('pha v3-6: Ve man gui — xem lai tu man xac nhan; doi C8 sinh C9 trong thi an nut toi khi tra loi C9', async () => {
  const st = boNho(), sv = serverV3()
  const c = khach3(st, sv)
  await c.traLoi('A1-PHUT-NGAY', '', 10)
  await c.traLoi(P, '', ['A', 'B', 'C'])
  await c.traLoi(R, '', ['C', 'A', 'B'])
  for (const it of ['C', 'A', 'B']) await c.traLoi('B6-TRA-LOI', it, ['so'])
  await c.traLoi('C5-HINH-THUC-NGUON', '', ['khong_can'])
  await c.traLoi('C8-CANH-BAO', '', 'khong_can')
  await c.traLoi('D4-GOP-Y', '', '')
  let steps = c.steps()
  assert.equal(L.cauChuaTraLoi(steps, c.ans), steps.length, 'xong -> man xac nhan')
  const xemLai = true
  // moi cau khi xem lai deu co nut tat
  for (let i = 0; i < steps.length; i++) assert.ok(L.coNutVeGui(xemLai, steps, c.ans))
  // doi C8 -> C9 hien, chua tra loi -> khong tat duoc (phai di tiep)
  await c.traLoi('C8-CANH-BAO', '', 'can')
  steps = c.steps()
  assert.ok(!L.coNutVeGui(xemLai, steps, c.ans))
  await c.traLoi('C9-LOAI-CANH-BAO', '', ['dt'])
  assert.ok(L.coNutVeGui(xemLai, c.steps(), c.ans))
  // doi B2 sang muc moi -> B6 cua muc moi trong -> an nut
  await c.traLoi(R, '', ['C', 'A', 'B'].reverse())
  assert.ok(L.coNutVeGui(xemLai, c.steps(), c.ans), 'cung tap muc, doi thu tu -> B6 giu nguyen')
  await c.traLoi(P, '', ['A', 'B', 'C', 'D'])
  await c.traLoi(R, '', ['D', 'A', 'B'])
  assert.ok(!L.coNutVeGui(xemLai, c.steps(), c.ans))
  assert.deepEqual(sv.luu, c.ans)
})

test('pha v3-7: hang doi co cau bi tu choi luc bam Gui (mat mang truoc do) -> bao dung cau, khong nop; "Van gui" moi nop', async () => {
  const st = boNho(), sv = serverV3()
  const c = khach3(st, sv)
  await c.traLoi('A1-PHUT-NGAY', '', 10)
  await c.traLoi('C8-CANH-BAO', '', 'rat_can')
  sv.mang = false
  await c.traLoi('C9-LOAI-CANH-BAO', '', ['dt'])
  await c.traLoi('D4-GOP-Y', '', 'ok')
  sv.mang = true
  // tab khac doi C8 -> "khong can" (server xoa C9, C9 dang an): hang doi tab nay gui C9 -> 422
  await sv.gui({ token: 't', question_id: 'C8-CANH-BAO', item: '', value: 'khong_can' })
  const r = await c.nop()
  assert.deepEqual(r.tuChoi.map((x) => x.key), ['C9-LOAI-CANH-BAO|'])
  assert.equal(sv.goiNop, 0)
  assert.equal(sv.luu['D4-GOP-Y|'], 'ok', 'cau con lai van gui')
  c.tuChoi = r.tuChoi
  // giao dien van tuong C8 = rat_can (chua tai lai) -> C9 con buoc -> bao; nguoi dung bam "Van gui"
  assert.equal(L.tuChoiCon(c.tuChoi, c.steps()).length, 1)
  assert.deepEqual((await c.nop()).tuChoi.length, 1, 'bam Gui lan nua van chan')
  const r2 = await c.nop(true)
  assert.equal(r2.daNop, true)
  assert.equal(sv.goiNop, 1)
})
