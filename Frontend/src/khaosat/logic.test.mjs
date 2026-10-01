// Test logic thuan giao dien khao sat (B46, v2 B50). Chay: node --test src/khaosat/logic.test.mjs (tu Frontend/)
import test from 'node:test'
import assert from 'node:assert/strict'
import * as L from './logic.js'

// Mau rut gon dung dang GET /cau-hoi v2 (docs/khao-sat-v2.md §9), thu tu A -> B -> C -> D
const BUCKET = [{ id: 'lt1', label: '<1', value: 0.5 }, { id: 'p1_5', label: '1–5', value: 3 }]
const Q = [
  { id: 'A1-PHUT-NGAY', block: 'A', type: 'number', text: 'Mỗi **ngày làm việc** mất bao nhiêu phút?', unit: 'phút',
    min: 0, max: 480, step: 5, required: true, options: [], items: [] },
  { id: 'A3-THOI-GIAN-1-CAU', block: 'A', type: 'choice', text: 'Mất bao lâu?', options: BUCKET, required: true },
  { id: 'B1-CAU-CAN', block: 'B', type: 'pick_list', text: 'Chọn câu', required: false, options: [],
    items: [{ id: 'SX-01', label: 'Sản lượng ca' }, { id: 'SX-02', label: 'Lỗi' }, { id: 'SX-03', label: 'Dừng máy' },
      { id: 'SX-04', label: 'Tồn' }] },
  { id: 'B2-TOP3', block: 'B', type: 'rank', text: 'Xếp 3', options_from: 'B1-CAU-CAN', max: 3, options: [] },
  { id: 'B3-TAN-SUAT', block: 'B', type: 'choice', text: '“{item}” — thường xuyên?', repeat_for: 'B2-TOP3',
    options: [{ id: 'ngay', label: 'Hằng ngày', value: 22 }] },
  { id: 'B4-PHUT-MOI-LAN', block: 'B', type: 'choice', text: '“{item}” — bao lâu?', repeat_for: 'B2-TOP3', options: BUCKET },
  { id: 'B5-THEM', block: 'B', type: 'text', text: 'Còn câu nào?', required: false, options: [] },
  { id: 'C1-UU-TIEN', block: 'C', type: 'rank', text: 'Sun nên làm gì trước?', options_from: 'fixed', max: 3,
    options: [{ id: 'M1', label: 'Hỏi là có số', note: 'Giai đoạn 1' }, { id: 'M2', label: 'Số khớp', note: 'Giai đoạn 1' },
      { id: 'M3', label: 'So sánh kỳ' }, { id: 'M4', label: 'Vì sao' }] },
  { id: 'D1-TIN-MES', block: 'D', type: 'scale', text: 'Tin MES?', min: 1, max: 5, min_label: 'Hay kiểm', max_label: 'Dùng thẳng' },
  { id: 'D2-DE-TIN', block: 'D', type: 'multi', text: 'Cần kèm gì?', options: [{ id: 'nguon', label: 'Nguồn' }, { id: 'nut', label: 'Nút' }] },
  { id: 'D4-GOP-Y', block: 'D', type: 'text', text: 'Góp ý', required: false, options: [] },
]
const BLOCKS = [{ id: 'A', label: 'Hiện trạng' }, { id: 'B', label: 'Nhu cầu' }, { id: 'C', label: 'Mốc & kỳ vọng' },
  { id: 'D', label: 'Niềm tin' }]
const q = Object.fromEntries(Q.map((x) => [x.id, x]))

function boNho() {
  const m = new Map()
  return {
    getItem: (k) => (m.has(k) ? m.get(k) : null),
    setItem: (k, v) => m.set(k, String(v)),
    removeItem: (k) => m.delete(k),
    m,
  }
}

test('mo rong repeat_for: chua xep -> giu cho theo max, da xep -> moi muc mot buoc dung thu tu hang', () => {
  const s0 = L.moRong(Q, {})
  // 2 A + B1 + B2 + 3 B3 + 3 B4 + B5 + C1 + 3 D = 15
  assert.equal(s0.length, 15)
  const cho = s0.filter((s) => s.q.id === 'B3-TAN-SUAT')
  assert.equal(cho.length, 3)
  assert.ok(cho.every((s) => s.cho && s.item === null))
  // pick_list da chon 2 muc, rank chua xep -> giu cho 2 (khong qua so muc co the xep)
  assert.equal(L.moRong(Q, { 'B1-CAU-CAN|': ['SX-01', 'SX-02'] }).filter((s) => s.q.id === 'B4-PHUT-MOI-LAN').length, 2)
  const a = { 'B1-CAU-CAN|': ['SX-01', 'SX-02', 'SX-03'], 'B2-TOP3|': ['SX-03', 'SX-01'] }
  const s1 = L.moRong(Q, a)
  const b3 = s1.filter((s) => s.q.id === 'B3-TAN-SUAT')
  assert.deepEqual(b3.map((s) => s.item), ['SX-03', 'SX-01'])
  assert.deepEqual(b3.map((s) => s.key), ['B3-TAN-SUAT|SX-03', 'B3-TAN-SUAT|SX-01'])
  assert.ok(b3.every((s) => !s.cho))
  // thu tu: B3 x2 roi B4 x2, nam giua B2 va B5
  const ids = s1.map((s) => s.q.id)
  assert.equal(ids.indexOf('B3-TAN-SUAT'), ids.indexOf('B2-TOP3') + 1)
  assert.equal(ids.lastIndexOf('B4-PHUT-MOI-LAN') + 1, ids.indexOf('B5-THEM'))
  assert.equal(s1.length, 13)
})

test('bo qua khi rong: pick_list chon 0 -> bo rank dong + moi cau repeat_for cua no; rank fixed khong bi bo', () => {
  const s = L.moRong(Q, { 'B1-CAU-CAN|': [] })
  const ids = s.map((x) => x.q.id)
  assert.ok(!ids.includes('B2-TOP3') && !ids.includes('B3-TAN-SUAT') && !ids.includes('B4-PHUT-MOI-LAN'))
  assert.ok(ids.includes('B5-THEM') && ids.includes('C1-UU-TIEN'))
  // A1, A3, B1, B5, C1, D1, D2, D4
  assert.equal(s.length, 8)
  // bo cau khong co pick_list nguon (bi loc theo vai tro) -> rank dong + repeat cung bo, khong nem
  const khongNguon = Q.filter((x) => x.id !== 'B1-CAU-CAN')
  assert.deepEqual(L.moRong(khongNguon, {}).map((x) => x.q.id).filter((x) => x.startsWith('B')), ['B5-THEM'])
  // pick_list chua tra loi -> rank van hien (nguoi dung se toi pick_list truoc)
  assert.ok(L.moRong(Q, {}).some((x) => x.q.id === 'B2-TOP3'))
})

test('rank lay lua chon tu pick_list da luu (thu tu items), fixed dung options + note; nhan muc repeat_for', () => {
  const a = { 'B1-CAU-CAN|': ['SX-04', 'SX-02'] }
  assert.deepEqual(L.luaChonRank(Q, q['B2-TOP3'], a).map((o) => o.id), ['SX-02', 'SX-04'])
  assert.equal(L.luaChonRank(Q, q['B2-TOP3'], a)[0].label, 'Lỗi')
  assert.deepEqual(L.luaChonRank(Q, q['B2-TOP3'], {}), [])
  const f = L.luaChonRank(Q, q['C1-UU-TIEN'], {})
  assert.deepEqual(f.map((o) => o.id), ['M1', 'M2', 'M3', 'M4'])
  assert.equal(f[0].note, 'Giai đoạn 1')
  assert.equal(f[2].note, null)
  assert.ok(L.laRankDong(q['B2-TOP3']) && !L.laRankDong(q['C1-UU-TIEN']) && !L.laRankDong(q['B1-CAU-CAN']))
  assert.equal(L.nhanMuc(Q, q['B3-TAN-SUAT'], 'SX-03'), 'Dừng máy')
  assert.equal(L.nhanMuc(Q, q['B3-TAN-SUAT'], 'SX-99'), 'SX-99')
  assert.equal(L.thayItem(q['B3-TAN-SUAT'].text, 'Dừng máy $&'), '“Dừng máy $&” — thường xuyên?')
  assert.equal(L.thayItem('không có mục', 'x'), 'không có mục')
  assert.equal(L.maxRank({ type: 'rank' }), 3)
  assert.equal(L.maxRank({ type: 'rank', max: 2 }), 2)
})

test('sauKhiLuu: xoa day chuyen giong server (pick_list -> rank -> repeat_for)', () => {
  const a = {
    'A1-PHUT-NGAY|': 30, 'B1-CAU-CAN|': ['SX-01', 'SX-02', 'SX-03'], 'B2-TOP3|': ['SX-01', 'SX-02'],
    'B3-TAN-SUAT|SX-01': 'ngay', 'B3-TAN-SUAT|SX-02': 'ngay', 'B4-PHUT-MOI-LAN|SX-02': 'lt1', 'B5-THEM|': '',
  }
  // doi rank: bo SX-01 -> chi bo o lap cua SX-01
  let r = L.sauKhiLuu(Q, a, 'B2-TOP3|', ['SX-02', 'SX-03'])
  assert.deepEqual(r.xoa, ['B3-TAN-SUAT|SX-01'])
  assert.equal(r.answers['B3-TAN-SUAT|SX-02'], 'ngay')
  // doi pick_list van chua rank cu -> rank giu nguyen
  r = L.sauKhiLuu(Q, a, 'B1-CAU-CAN|', ['SX-01', 'SX-02', 'SX-04'])
  assert.deepEqual(r.xoa, [])
  // doi pick_list lam rank khong con nam tron -> bo CA rank + moi o lap
  r = L.sauKhiLuu(Q, a, 'B1-CAU-CAN|', ['SX-02', 'SX-03'])
  assert.deepEqual(r.xoa.sort(), ['B2-TOP3|', 'B3-TAN-SUAT|SX-01', 'B3-TAN-SUAT|SX-02', 'B4-PHUT-MOI-LAN|SX-02'].sort())
  assert.equal(r.answers['A1-PHUT-NGAY|'], 30)
  assert.equal(r.answers['B5-THEM|'], '')
  // buoc tinh lai: rank chua tra loi -> cau chua tra loi dau tien la B2-TOP3
  const st = L.moRong(Q, r.answers)
  assert.equal(st[L.cauChuaTraLoi(st, { ...r.answers, 'A3-THOI-GIAN-1-CAU|': 'lt1' })].q.id, 'B2-TOP3')
  // pick_list -> rong: bo rank va lap, buoc khong con B2..B4
  r = L.sauKhiLuu(Q, a, 'B1-CAU-CAN|', [])
  assert.ok(!('B2-TOP3|' in r.answers))
  assert.ok(!L.moRong(Q, r.answers).some((s) => s.q.id === 'B2-TOP3'))
  // khong sua doi tuong goc
  assert.deepEqual(a['B2-TOP3|'], ['SX-01', 'SX-02'])
  assert.ok('B3-TAN-SUAT|SX-01' in a)
  // cau thuong: khong xoa gi
  assert.deepEqual(L.sauKhiLuu(Q, a, 'A1-PHUT-NGAY|', 45).xoa, [])
})

test('phuThuoc: cau nguon -> moi cau phu thuoc (bac cau)', () => {
  const p = L.phuThuoc(Q)
  assert.deepEqual(p['B1-CAU-CAN'].sort(), ['B2-TOP3', 'B3-TAN-SUAT', 'B4-PHUT-MOI-LAN'])
  assert.deepEqual(p['B2-TOP3'].sort(), ['B3-TAN-SUAT', 'B4-PHUT-MOI-LAN'])
  assert.equal(p['C1-UU-TIEN'], undefined)
  assert.equal(p['A1-PHUT-NGAY'], undefined)
})

test('tien do va con ~N phut; tien do theo khoi A/B/C/D', () => {
  const steps = L.moRong(Q, {})
  let t = L.tienDo(steps, {}, 540)
  assert.deepEqual([t.xong, t.tong, t.con, t.phut, t.phanTram], [0, 15, 15, 9, 0])
  const a = { 'A1-PHUT-NGAY|': 30, 'A3-THOI-GIAN-1-CAU|': 'lt1', 'B1-CAU-CAN|': ['SX-01'] }
  t = L.tienDo(steps, a, 540)
  assert.deepEqual([t.xong, t.con, t.phut], [3, 12, 8])
  // buoc giu cho khong bao gio tinh la xong
  assert.equal(L.tienDo(steps, { 'B3-TAN-SUAT|?0': 'ngay' }, 540).xong, 0)
  // khoi: A xong (dam), dang o B (sang), C/D chua
  const s2 = L.moRong(Q, a)
  const vt = s2.findIndex((s) => s.q.id === 'B2-TOP3')
  const k = L.tienDoKhoi(s2, a, BLOCKS, vt)
  assert.deepEqual(k.map((x) => x.id), ['A', 'B', 'C', 'D'])
  assert.deepEqual(k.map((x) => x.trangThai), ['xong', 'dang', 'chua', 'chua'])
  assert.equal(k[0].phanTram, 100)
  assert.equal(k[1].label, 'Nhu cầu')
  // B: pick_list da chon 1 -> 1 rank + 1 B3 + 1 B4 + B5 = 5 buoc, 1 xong
  assert.deepEqual([k[1].tong, k[1].xong], [5, 1])
  // quay lai khoi A: A la doan sang, du da xong
  assert.equal(L.tienDoKhoi(s2, a, BLOCKS, 0)[0].trangThai, 'dang')
  // khong co blocks tu server -> tu suy tu buoc
  assert.deepEqual(L.tienDoKhoi(s2, a, null, 0).map((x) => x.id), ['A', 'B', 'C', 'D'])
  // so_giay thieu / am -> khong NaN
  assert.ok(Number.isFinite(L.tienDo(steps, {}, undefined).phut))
  assert.equal(L.demDaTraLoi(s2, a), 3)
})

test('tim cau chua tra loi de lam tiep (ca cau text da gui "")', () => {
  const b = L.dapAnTuServer([
    { question_id: 'A1-PHUT-NGAY', item: '', value: 10 }, { question_id: 'A3-THOI-GIAN-1-CAU', item: '', value: 'lt1' },
    { question_id: 'B1-CAU-CAN', item: '', value: ['SX-01', 'SX-02'] }, { question_id: 'B2-TOP3', item: '', value: ['SX-02', 'SX-01'] },
    { question_id: 'B3-TAN-SUAT', item: 'SX-02', value: 'ngay' }, { question_id: 'B3-TAN-SUAT', item: 'SX-01', value: 'ngay' },
  ])
  const s = L.moRong(Q, b)
  assert.equal(s[L.cauChuaTraLoi(s, b)].key, 'B4-PHUT-MOI-LAN|SX-02')
  const het = Object.fromEntries(s.map((x) => [x.key, 'x']))
  assert.equal(L.cauChuaTraLoi(s, het), s.length)
  assert.equal(L.cauChuaTraLoi(L.moRong(Q, {}), {}), 0)
})

test('doi ngon ngu giu dap an va vi tri (ca buoc lap co item)', () => {
  const a = { 'B1-CAU-CAN|': ['SX-01', 'SX-03'], 'B2-TOP3|': ['SX-03', 'SX-01'], 'B3-TAN-SUAT|SX-03': 'ngay' }
  const s = L.moRong(Q, a)
  const vt = s.findIndex((x) => x.key === 'B3-TAN-SUAT|SX-01')
  const QEN = Q.map((x) => ({ ...x, text: 'EN ' + x.text, items: (x.items || []).map((i) => ({ ...i, label: 'EN ' + i.label })) }))
  const truoc = JSON.stringify(a)
  const r = L.doiNgonNgu(s, vt, QEN, a)
  assert.equal(JSON.stringify(r.answers), truoc)
  assert.equal(r.steps[r.viTri].key, 'B3-TAN-SUAT|SX-01')
  assert.equal(L.nhanMuc(QEN, r.steps[r.viTri].q, 'SX-01'), 'EN Sản lượng ca')
  assert.ok(r.steps[0].q.text.startsWith('EN '))
})

test('hopLe theo kieu cau §2', () => {
  const n = q['A1-PHUT-NGAY']
  assert.ok(L.hopLe(n, 0) && L.hopLe(n, 480) && L.hopLe(n, 12.5))
  assert.ok(!L.hopLe(n, -1) && !L.hopLe(n, 481) && !L.hopLe(n, null) && !L.hopLe(n, '5') && !L.hopLe(n, NaN))
  assert.ok(L.hopLe(q['A3-THOI-GIAN-1-CAU'], 'lt1') && !L.hopLe(q['A3-THOI-GIAN-1-CAU'], 'x'))
  const m = q['D2-DE-TIN']
  assert.ok(L.hopLe(m, ['nguon']) && !L.hopLe(m, []) && !L.hopLe(m, ['nguon', 'nguon']) && !L.hopLe(m, ['x']))
  const sc = q['D1-TIN-MES']
  assert.ok(L.hopLe(sc, 1) && L.hopLe(sc, 5) && !L.hopLe(sc, 0) && !L.hopLe(sc, 6) && !L.hopLe(sc, 2.5) && !L.hopLe(sc, '3'))
  const p = q['B1-CAU-CAN']
  assert.ok(L.hopLe(p, []) && L.hopLe(p, ['SX-01', 'SX-04']) && !L.hopLe(p, ['SX-99']) && !L.hopLe(p, ['SX-01', 'SX-01']))
  assert.ok(!L.hopLe(p, null))
  const rk = q['B2-TOP3']
  const ds = L.luaChonRank(Q, rk, { 'B1-CAU-CAN|': ['SX-01', 'SX-02', 'SX-03', 'SX-04'] })
  assert.ok(L.hopLe(rk, ['SX-02'], ds) && L.hopLe(rk, ['SX-02', 'SX-01', 'SX-04'], ds))
  assert.ok(!L.hopLe(rk, [], ds) && !L.hopLe(rk, ['SX-01', 'SX-02', 'SX-03', 'SX-04'], ds) && !L.hopLe(rk, ['SX-01', 'SX-01'], ds))
  assert.ok(!L.hopLe(rk, ['SX-01'], []))
  assert.ok(L.hopLe(q['C1-UU-TIEN'], ['M3', 'M1']) && !L.hopLe(q['C1-UU-TIEN'], ['M9']))
  assert.ok(L.hopLe(q['D4-GOP-Y'], '') && !L.hopLe({ type: 'text', required: true }, '  '))
  assert.ok(!L.hopLe(q['D4-GOP-Y'], 'a'.repeat(2001)))
  assert.ok(!L.hopLe({ type: 'need3', options: [{ id: 'a' }] }, 'a'), 'type v1 khong con hop le')
  // tu sang: choice / scale; con lai can nut Tiep
  assert.ok(L.tuDongSang(q['A3-THOI-GIAN-1-CAU']) && L.tuDongSang(q['D1-TIN-MES']))
  for (const id of ['A1-PHUT-NGAY', 'B1-CAU-CAN', 'B2-TOP3', 'D2-DE-TIN', 'D4-GOP-Y']) assert.ok(!L.tuDongSang(q[id]), id)
})

test('so: doc chuoi, kep min/max, nut -/+ theo step', () => {
  const n = q['A1-PHUT-NGAY']
  assert.equal(L.docSo(''), null)
  assert.equal(L.docSo('  '), null)
  assert.equal(L.docSo('12,5'), 12.5)
  assert.equal(L.docSo('abc'), null)
  assert.equal(L.docSo(7), 7)
  assert.equal(L.kepSo(999, n), 480)
  assert.equal(L.kepSo(-3, n), 0)
  assert.equal(L.kepSo(37, n), 37)
  assert.equal(L.kepSo(null, n), null)
  assert.equal(L.buocSo(null, n, 1), 5)
  assert.equal(L.buocSo(null, n, -1), 0)
  assert.equal(L.buocSo(12, n, 1), 17)
  assert.equal(L.buocSo(2, n, -1), 0)
  assert.equal(L.buocSo(478, n, 1), 480)
  // step thieu -> 1; float khong loi lam tron
  assert.equal(L.buocSo(0.1, { min: 0, max: 1, step: 0.2 }, 1), 0.3)
  assert.equal(L.buocSo(3, { min: 0, max: 200 }, 1), 4)
})

test('chu dam **...**, san pham mac dinh / chon san pham khi >= 2 active', () => {
  assert.deepEqual(L.tachDam('Mỗi **ngày** mất **bao lâu**?'),
    [{ dam: false, chu: 'Mỗi ' }, { dam: true, chu: 'ngày' }, { dam: false, chu: ' mất ' }, { dam: true, chu: 'bao lâu' },
      { dam: false, chu: '?' }])
  assert.deepEqual(L.tachDam('không đậm'), [{ dam: false, chu: 'không đậm' }])
  assert.deepEqual(L.tachDam('lẻ ** không đóng'), [{ dam: false, chu: 'lẻ ** không đóng' }])
  assert.deepEqual(L.tachDam(null), [])
  const mot = { products: [{ id: 'chat_ai', active: true }, { id: 'mes', active: false }], product_default: 'chat_ai' }
  assert.equal(L.sanPhamMacDinh(mot), 'chat_ai')
  assert.equal(L.canChonSanPham(mot), false)
  const hai = { products: [{ id: 'chat_ai', active: true }, { id: 'mes', active: true }], product_default: null }
  assert.equal(L.sanPhamMacDinh(hai), null)
  assert.equal(L.canChonSanPham(hai), true)
  assert.deepEqual(L.sanPhamActive(hai).map((p) => p.id), ['chat_ai', 'mes'])
  // server quen product_default nhung chi 1 active -> tu dung san pham do, khong hien man chon
  assert.equal(L.sanPhamMacDinh({ products: [{ id: 'chat_ai', active: true }] }), 'chat_ai')
  // server v1 khong co products -> khong chon, khong gui product
  assert.equal(L.sanPhamMacDinh({}), null)
  assert.equal(L.canChonSanPham({}), false)
  assert.equal(L.canChonSanPham(null), false)
})

test('hang doi gui lai khi mat mang', async () => {
  const st = boNho()
  const k = 'abc'
  const b1 = { token: 't', question_id: 'A1-PHUT-NGAY', item: '', value: 10 }
  const b2 = { token: 't', question_id: 'B2-TOP3', item: '', value: ['SX-01'] }
  const b3 = { token: 't', question_id: 'B3-TAN-SUAT', item: 'SX-01', value: 'ngay' }
  L.themHangDoi(st, k, b1)
  L.themHangDoi(st, k, b2)
  L.themHangDoi(st, k, b3)
  // tra loi lai A1 khi van mat mang: mot ban, ban moi, THAY TAI CHO
  assert.equal(L.themHangDoi(st, k, { ...b1, value: 20 }), 3)
  assert.deepEqual(L.docHangDoi(st, k).map((b) => b.question_id), ['A1-PHUT-NGAY', 'B2-TOP3', 'B3-TAN-SUAT'])
  assert.equal(L.docHangDoi(st, k)[0].value, 20)
  const da = []
  let r = await L.guiHangDoi(st, k, async (b) => { da.push(b.question_id); return { ok: false, loiMang: true, status: 0 } })
  assert.deepEqual([r.daGui, r.con, da], [0, 3, ['A1-PHUT-NGAY']])
  r = await L.guiHangDoi(st, k, async () => ({ ok: false, status: 503 }))
  assert.equal(r.con, 3)
  r = await L.guiHangDoi(st, k, async () => ({ ok: false, status: 429 }))
  assert.equal(r.con, 3)
  const thuTu = []
  r = await L.guiHangDoi(st, k, async (b) => {
    thuTu.push(b.question_id)
    return b.question_id === 'B3-TAN-SUAT' ? { ok: false, status: 422 } : { ok: true, status: 200 }
  })
  assert.deepEqual(thuTu, ['A1-PHUT-NGAY', 'B2-TOP3', 'B3-TAN-SUAT'])
  assert.deepEqual([r.daGui, r.con, r.boQua.length, r.boQua[0].status], [2, 0, 1, 422])
  assert.equal(st.m.has('khaosat:hangdoi:abc'), false)
  st.setItem('khaosat:hangdoi:abc', '{hong')
  assert.deepEqual(L.docHangDoi(st, k), [])
  const g = L.gopHangDoi({ 'A1-PHUT-NGAY|': 10 }, [b2, { ...b1, value: 20 }])
  assert.deepEqual(g, { 'A1-PHUT-NGAY|': 20, 'B2-TOP3|': ['SX-01'] })
  assert.ok(L.nenGuiLai({ loiMang: true }) && !L.nenGuiLai({ status: 403 }) && !L.nenGuiLai({ status: 404 }))
})

test('hang doi: cau nguon moi luu luon dung truoc cau phu thuoc dau tien, rac bi bo', () => {
  const st = boNho()
  const k = 'q'
  const P = L.phuThuoc(Q)
  L.themHangDoi(st, k, { question_id: 'A1-PHUT-NGAY', item: '', value: 5 }, P)
  L.themHangDoi(st, k, { question_id: 'B3-TAN-SUAT', item: 'SX-01', value: 'ngay' }, P)
  L.themHangDoi(st, k, { question_id: 'B3-TAN-SUAT', item: 'SX-02', value: 'ngay' }, P)
  L.themHangDoi(st, k, { question_id: 'B2-TOP3', item: '', value: ['SX-01', 'SX-02'] }, P)
  assert.deepEqual(L.docHangDoi(st, k).map((b) => L.khoa(b.question_id, b.item)),
    ['A1-PHUT-NGAY|', 'B2-TOP3|', 'B3-TAN-SUAT|SX-01', 'B3-TAN-SUAT|SX-02'])
  // pick_list moi luu sau -> chen truoc ca rank
  L.themHangDoi(st, k, { question_id: 'B1-CAU-CAN', item: '', value: ['SX-01', 'SX-02'] }, P)
  assert.deepEqual(L.docHangDoi(st, k).map((b) => b.question_id),
    ['A1-PHUT-NGAY', 'B1-CAU-CAN', 'B2-TOP3', 'B3-TAN-SUAT', 'B3-TAN-SUAT'])
  // da o truoc -> thay tai cho
  L.themHangDoi(st, k, { question_id: 'B2-TOP3', item: '', value: ['SX-02'] }, P)
  assert.deepEqual(L.docHangDoi(st, k)[2].value, ['SX-02'])
  // khong co conCua: van thay tai cho, khong sap lai
  L.themHangDoi(st, k, { question_id: 'B3-TAN-SUAT', item: 'SX-01', value: 'x' })
  assert.deepEqual(L.docHangDoi(st, k)[3].value, 'x')
  st.setItem('khaosat:hangdoi:q', JSON.stringify([null, 'x', 1, [], {}, { question_id: 5 }, { question_id: 'a', item: 2 },
    { question_id: 'D4-GOP-Y', item: '', value: '' }]))
  assert.deepEqual(L.docHangDoi(st, k), [{ question_id: 'D4-GOP-Y', item: '', value: '' }])
})

test('phien, chu, docK', () => {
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
  L.themHangDoi(st, K, { k: K, token: 'tok-cu', question_id: 'A1-PHUT-NGAY', item: '', value: 5 })
  L.themHangDoi(st, K, { k: K, token: 'tok-cu', question_id: 'B2-TOP3', item: '', value: ['SX-01'] })
  assert.equal(L.chuyenPhienCu(st, K, 7), true)
  assert.deepEqual(L.docPhien(st, 'r7'), { token: 'tok-cu', lang: 'ko' })
  assert.deepEqual(L.docHangDoi(st, 'r7').map((b) => b.question_id), ['A1-PHUT-NGAY', 'B2-TOP3'])
  assert.equal(L.docPhien(st, K), null)
  assert.deepEqual(L.docHangDoi(st, K), [])
  assert.equal(L.chuyenPhienCu(st, K, 7), false)
  assert.equal(L.docHangDoi(st, 'r7').length, 2)
  L.luuPhien(st, K, { token: 'tok-khac', lang: 'vi' })
  assert.equal(L.chuyenPhienCu(st, K, 7), false)
  assert.equal(L.docPhien(st, 'r7').token, 'tok-cu')
  assert.equal(L.docPhien(st, K).token, 'tok-khac')
  assert.equal(L.chuyenPhienCu(st, '', 7), false)
  assert.equal(L.chuyenPhienCu(st, K, null), false)
  assert.equal(L.chuyenPhienCu(st, 'khong-co', 8), false)
  assert.equal(L.docPhien(st, 'r8'), null)
  const st2 = boNho()
  L.luuPhien(st2, K, { token: 'x', lang: 'vi' })
  assert.equal(L.chuyenPhienCu(st2, K, 1), true)
  assert.deepEqual(L.docHangDoi(st2, 'r1'), [])
  assert.equal(st2.m.has('khaosat:hangdoi:r1'), false)
  const st3 = boNho()
  L.luuPhien(st3, K, { token: 'y', lang: 'vi' })
  const set = st3.setItem
  st3.setItem = () => { const e = new Error('day'); e.name = 'QuotaExceededError'; throw e }
  assert.throws(() => L.chuyenPhienCu(st3, K, 2), { name: 'QuotaExceededError' })
  st3.setItem = set
  assert.equal(L.docPhien(st3, K).token, 'y')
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
  assert.deepEqual(L.boNhaMay(['DJVN'], 'TMS'), ['DJVN', 'TMS'])
  assert.deepEqual(L.boNhaMay(null, 'TMS', TT), ['TMS'])
  assert.deepEqual(L.boNhaMay([], 'HN', TT), [])
  // rank dung batTat: toi da max, bo mot muc thi muc sau don len
  let r = []
  for (const id of ['M3', 'M1', 'M4', 'M2']) r = L.batTat(r, id, 3)
  assert.deepEqual(r, ['M3', 'M1', 'M4'])
  assert.deepEqual(L.batTat(r, 'M3', 3), ['M1', 'M4'])
})

// ---------------------------------------------------------------- B50b (§10): xem lai, gioi thieu, xac nhan gui
// Bai lam du (moi buoc co dap an) cho bo Q o dau file
const DU = {
  'A1-PHUT-NGAY|': 30, 'A3-THOI-GIAN-1-CAU|': 'lt1', 'B1-CAU-CAN|': ['SX-01', 'SX-02'], 'B2-TOP3|': ['SX-02', 'SX-01'],
  'B3-TAN-SUAT|SX-02': 'ngay', 'B3-TAN-SUAT|SX-01': 'ngay', 'B4-PHUT-MOI-LAN|SX-02': 'lt1', 'B4-PHUT-MOI-LAN|SX-01': 'p1_5',
  'B5-THEM|': '', 'C1-UU-TIEN|': ['M1'], 'D1-TIN-MES|': 4, 'D2-DE-TIN|': ['nguon'], 'D4-GOP-Y|': '',
}

test('B50b loi 1: cau tu sang (choice / scale) co nut Tiep khi DA co dap an, chua co thi khong', () => {
  assert.ok(!L.coNutTiep(q['A3-THOI-GIAN-1-CAU'], undefined), 'cau moi: cham la sang, khong can nut')
  assert.ok(L.coNutTiep(q['A3-THOI-GIAN-1-CAU'], 'lt1'))
  assert.ok(!L.coNutTiep(q['D1-TIN-MES'], undefined))
  assert.ok(L.coNutTiep(q['D1-TIN-MES'], 1))
  for (const id of ['A1-PHUT-NGAY', 'B1-CAU-CAN', 'B2-TOP3', 'B5-THEM', 'C1-UU-TIEN', 'D2-DE-TIN']) {
    assert.ok(L.coNutTiep(q[id], undefined), id + ' luon co nut Tiep')
  }
})

test('B50b loi 1: xong -> Xem lai -> di het A→B→C→D chi bang nut Tiep, khong chon lai, khong gui lai cau tu sang', () => {
  const steps = L.moRong(Q, DU)
  assert.equal(L.cauChuaTraLoi(steps, DU), steps.length, 'bai du')
  // Xem lai = ve cau dau (viTri 0)
  let viTri = 0
  let man = 'cau'
  const khoiDaQua = []
  const guiLai = []
  let buoc = 0
  while (man === 'cau' && buoc++ < 100) {
    const s = steps[viTri]
    if (khoiDaQua[khoiDaQua.length - 1] !== s.q.block) khoiDaQua.push(s.q.block)
    const dapAn = DU[s.key]
    assert.ok(L.coNutTiep(s.q, dapAn), 'ket o ' + s.key + ': khong co nut Tiep')
    if (L.tuDongSang(s.q)) {
      const b = L.buocSau(steps, viTri)
      viTri = b.viTri
      man = b.man
    } else {
      // nut submit cua cau khong tu sang: gia tri dang nhap = dap an cu, hop le -> App.traLoi tien 1 buoc
      const ds = s.q.type === 'rank' ? L.luaChonRank(Q, s.q, DU) : null
      assert.ok(L.hopLe(s.q, dapAn, ds), 'dap an cu cua ' + s.key + ' phai hop le de bam Tiep')
      guiLai.push(s.key)
      viTri += 1
      man = viTri >= steps.length ? 'xac-nhan' : 'cau'
    }
  }
  assert.equal(man, 'xac-nhan')
  assert.deepEqual(khoiDaQua, ['A', 'B', 'C', 'D'])
  assert.ok(guiLai.every((k) => !L.tuDongSang(L.timCau(Q, k.split('|')[0]))), 'cau tu sang bi gui lai: ' + guiLai)
})

test('B50b loi 1: Quay lai qua ranh gioi khoi — dau B ve cuoi A, dau C ve cuoi B, cau dau khong quay', () => {
  const steps = L.moRong(Q, DU)
  for (const [khoi, truoc] of [['B', 'A'], ['C', 'B'], ['D', 'C']]) {
    const dau = steps.findIndex((s) => s.q.block === khoi)
    const i = L.buocTruoc(dau)
    assert.equal(steps[i].q.block, truoc)
    assert.equal(i, steps.map((s) => s.q.block).lastIndexOf(truoc))
    assert.ok(L.coNutTiep(steps[i].q, DU[steps[i].key]))
    assert.equal(L.buocSau(steps, i).viTri, dau)
  }
  assert.equal(L.buocTruoc(0), null)
  assert.deepEqual(L.buocSau(steps, steps.length - 1), { viTri: steps.length, man: 'xac-nhan' })
})

test('B50b loi 2: phanTichGioiThieu — ## tieu de, - gach dau dong, dong trong ngat doan, ** de ChuDam', () => {
  const s = '## Sun là gì\nSun là **trợ lý AI** gắn vào MES.\nHỏi bằng tiếng Việt.\n\n## Khảo sát để làm gì\n' +
    '- Đo **thời gian** tìm số\n- Chọn việc làm trước\n\nĐoạn cuối\r\n'
  const k = L.phanTichGioiThieu(s)
  assert.deepEqual(k.map((x) => x.loai), ['tieu_de', 'doan', 'tieu_de', 'ds', 'doan'])
  assert.equal(k[0].chu, 'Sun là gì')
  assert.equal(k[1].chu, 'Sun là **trợ lý AI** gắn vào MES. Hỏi bằng tiếng Việt.')
  assert.deepEqual(k[3].muc, ['Đo **thời gian** tìm số', 'Chọn việc làm trước'])
  assert.deepEqual(L.tachDam(k[3].muc[0]).filter((d) => d.dam).map((d) => d.chu), ['thời gian'])
  assert.equal(k[4].chu, 'Đoạn cuối')
  // chuoi mot dong (intro cu) -> mot doan; rong / null -> khong khoi nao; '<b>' giu la chu (khong HTML)
  assert.deepEqual(L.phanTichGioiThieu('Một dòng'), [{ loai: 'doan', chu: 'Một dòng' }])
  assert.deepEqual(L.phanTichGioiThieu(null), [])
  assert.deepEqual(L.phanTichGioiThieu('\n\n'), [])
  assert.equal(L.phanTichGioiThieu('<b>x</b>')[0].chu, '<b>x</b>')
  // doan ngay sau danh sach (khong dong trong) la doan moi, khong dinh vao muc cuoi
  assert.deepEqual(L.phanTichGioiThieu('- a\nb').map((x) => x.loai), ['ds', 'doan'])
})

test('B50b loi 2: manMoDau — bai moi vao Gioi thieu (hoac chon san pham), bai do bo qua, da nop -> Cam on', () => {
  const mot = { products: [{ id: 'chat_ai', active: true }], product_default: 'chat_ai' }
  const hai = { products: [{ id: 'a', active: true }, { id: 'b', active: true }], product_default: null }
  assert.equal(L.manMoDau(mot, null), 'gioi-thieu')
  assert.equal(L.manMoDau(hai, null), 'san-pham')
  assert.equal(L.manMoDau(mot, { answers: [], submitted_at: null }), 'bai-do')
  assert.equal(L.manMoDau(mot, { answers: [] }), 'bai-do', 'server chua co submitted_at -> van la bai do')
  assert.equal(L.manMoDau(hai, { answers: [], submitted_at: '2026-09-30T08:00:00+00:00' }), 'cam-on')
})

// B50c (§11.2): mau rut gon dung khuon GET /danh-muc -> gioi_thieu
function gtMau(ten) {
  const muc = (n, icon) => Array.from({ length: n }, (_, i) => ({ icon, tieu_de: ten + ' muc ' + i, chu: 'chu ' + i }))
  return {
    nhan: 'NHAN ' + ten, tieu_de: 'Khảo sát về Sun ' + ten, phu_de: 'phu', thoi_gian_nhan: 'TG', thoi_gian: '**6 phút**',
    so_phan: '4 phần', cau_mau: 'Hỏi?', cta_tieu_de: 'Sẵn sàng?', cta_chu: 'cta', cta_nut: 'Bắt đầu ' + ten,
    the: [
      { so: '01', tieu_de: 'Sun là gì?', doan: 'd', tinh_nang_tieu_de: 'tn', tinh_nang: muc(5, 'tim'), ghi_chu_dam: 'g',
        ghi_chu: 'gc' },
      { so: '02', tieu_de: 'Để làm gì?', doan: 'd', chu_de: muc(4, 'dong_ho'), ket_qua: '**kq**' },
      { so: '03', tieu_de: 'Có gì?', doan: 'd', buoc: ['A', 'B', 'C', 'D'], tong_thoi_gian: 't', cach_lam_tieu_de: 'c',
        cach_lam: ['1', '2', '3', '4'] },
      { so: '04', tieu_de: 'Lưu ý', muc: muc(4, 'chu_y') },
    ],
  }
}

test('B50c: gioiThieuTrang — co gioi_thieu thi dung (dung ngon ngu, thieu ban -> vi), khong co / sai khuon -> null (ve intro)', () => {
  const dm = { intro: { vi: '## A' }, gioi_thieu: { vi: gtMau('vi'), en: gtMau('en'), ko: gtMau('ko') } }
  const g = L.gioiThieuTrang(dm, 'en')
  assert.equal(g.cta_nut, 'Bắt đầu en')
  assert.deepEqual(g.the.map((x) => x.so), ['01', '02', '03', '04'])
  assert.equal(g.the[0].tinh_nang.length, 5)
  assert.deepEqual(g.the[0].tinh_nang[0], { icon: 'tim', tieu_de: 'en muc 0', chu: 'chu 0' })
  assert.deepEqual(g.the[2].buoc, ['A', 'B', 'C', 'D'])
  assert.equal(g.the[3].muc.length, 4)
  assert.equal(L.gioiThieuTrang(dm, 'ko').nhan, 'NHAN ko')
  // doi ngon ngu tai cho: cung dm, khac lang -> khac chu, khong goi lai server
  assert.notEqual(L.gioiThieuTrang(dm, 'vi').tieu_de, L.gioiThieuTrang(dm, 'ko').tieu_de)
  assert.equal(L.gioiThieuTrang({ gioi_thieu: { vi: gtMau('vi') } }, 'ko').cta_nut, 'Bắt đầu vi')
  for (const x of [null, {}, { intro: { vi: 'x' } }, { gioi_thieu: null }, { gioi_thieu: 'chuoi' }, { gioi_thieu: [] },
    { gioi_thieu: { vi: null } }, { gioi_thieu: { vi: { ...gtMau('vi'), the: [] } } },
    { gioi_thieu: { vi: { ...gtMau('vi'), the: gtMau('vi').the.slice(0, 3) } } },
    { gioi_thieu: { vi: { ...gtMau('vi'), the: [null, 1, 2, 3] } } }]) {
    assert.equal(L.gioiThieuTrang(x, 'vi'), null, JSON.stringify(x))
  }
})

test('B50c: gioiThieuTrang — o thieu / sai kieu thanh chuoi rong / mang rong, khong nem', () => {
  const v = gtMau('vi')
  delete v.cta_nut
  v.the[0] = { so: 1, tinh_nang: 'tim' }
  v.the[1] = { chu_de: [null, { icon: 3, tieu_de: null, chu: 'c' }] }
  v.the[2] = { buoc: 'ABCD', cach_lam: [1, null] }
  v.the[3] = { muc: { icon: 'cam' } }
  const g = L.gioiThieuTrang({ gioi_thieu: { vi: v } }, 'vi')
  assert.equal(g.cta_nut, '')
  assert.equal(g.the[0].so, '1')
  assert.deepEqual(g.the[0].tinh_nang, [])
  assert.deepEqual(g.the[1].chu_de, [{ icon: '3', tieu_de: '', chu: 'c' }])
  assert.deepEqual(g.the[2].buoc, [])
  assert.deepEqual(g.the[2].cach_lam, ['1', ''])
  assert.deepEqual(g.the[3].muc, [])
})

test('B50b loi 3: thieuBatBuoc + tomTatGui — bang A-D, bo buoc giu cho va cau khong bat buoc', () => {
  const ans = { 'A1-PHUT-NGAY|': 30 }
  const steps = L.moRong(Q, ans)
  const thieu = L.thieuBatBuoc(steps, ans)
  assert.deepEqual(thieu.map((x) => x.key), ['A3-THOI-GIAN-1-CAU|', 'B2-TOP3|', 'C1-UU-TIEN|', 'D1-TIN-MES|', 'D2-DE-TIN|'])
  for (const x of thieu) assert.equal(steps[x.viTri].key, x.key)
  const bang = L.tomTatGui(steps, ans, BLOCKS)
  assert.deepEqual(bang.map((k) => k.id), ['A', 'B', 'C', 'D'])
  assert.deepEqual(bang[0], { id: 'A', label: 'Hiện trạng', xong: 1, tong: 2 })
  assert.equal(bang[1].xong, 0)
  // pick_list rong -> rank + lap bi bo qua hop le, khong tinh la thieu
  const ans2 = { ...DU, 'B1-CAU-CAN|': [] }
  delete ans2['B2-TOP3|']
  const st2 = L.moRong(Q, ans2)
  assert.deepEqual(L.thieuBatBuoc(st2, ans2), [])
  const st3 = L.moRong(Q, DU)
  assert.deepEqual(L.thieuBatBuoc(st3, DU), [])
  assert.ok(L.tomTatGui(st3, DU, BLOCKS).every((k) => k.xong === k.tong && k.tong > 0))
})

test('B50b loi 3: gioNop / laDaNop', () => {
  assert.ok(L.gioNop('2026-09-30T08:15:00+00:00', 'vi').includes('2026'))
  assert.ok(L.gioNop('2026-09-30T08:15:00+00:00', 'ko').length > 0)
  for (const x of [null, '', 'khong-phai-ngay', 123]) assert.equal(L.gioNop(x, 'vi'), '')
  assert.ok(L.laDaNop({ status: 409 }))
  assert.ok(!L.laDaNop({ status: 422 }) && !L.laDaNop(null))
})

test('B50b loi 3: nopBai — hang doi con (mat mang) thi KHONG goi /nop; het hang doi moi nop', async () => {
  const st = boNho()
  const K = 'r5'
  let goiNop = 0
  const nop = async () => {
    goiNop++
    return { ok: true, status: 200, data: { ok: true, submitted_at: '2026-09-30T08:00:00+00:00', thieu: ['D1-TIN-MES'] } }
  }
  L.themHangDoi(st, K, { token: 't', question_id: 'D4-GOP-Y', item: '', value: 'x' })
  const matMang = async () => ({ ok: false, status: 0, loiMang: true })
  assert.deepEqual(await L.nopBai(st, K, matMang, nop), { chuaGui: 1 })
  assert.equal(goiNop, 0)
  const coMang = async () => ({ ok: true, status: 200 })
  const r = await L.nopBai(st, K, coMang, nop)
  assert.deepEqual(r, { daNop: true, submitted_at: '2026-09-30T08:00:00+00:00', thieu: ['D1-TIN-MES'] })
  assert.equal(goiNop, 1)
  assert.deepEqual(L.docHangDoi(st, K), [])
  assert.deepEqual(await L.nopBai(st, K, coMang, async () => ({ ok: false, status: 404 })), { loi: 'loi_nop' })
  assert.deepEqual(await L.nopBai(st, K, coMang, async () => ({ ok: false, status: 403 })), { loi: 'loi_link_sai' })
  assert.deepEqual(await L.nopBai(st, K, coMang, async () => ({ ok: false, status: 0, loiMang: true })), { loi: 'loi_mat_mang' })
})
