// Logic thuan cua giao dien khao sat (B46, v2 B50) — khong React, khong DOM, khong fetch: test bang `node --test`.
// localStorage duoc truyen vao duoi dang `store` (getItem/setItem/removeItem) de test dung bo nho gia.
// Hop dong API: docs/khao-sat-v2.md §9.

export const LANGS = ['vi', 'en', 'ko']
export const MAX_TEXT = 2000
// rank khong ghi max -> 3 (dac ta: "xep 3 cau")
export const RANK_MAX = 3

export function khoa(qid, item = '') {
  return `${qid}|${item || ''}`
}

function tachKhoa(k) {
  const i = k.indexOf('|')
  return i < 0 ? [k, ''] : [k.slice(0, i), k.slice(i + 1)]
}

// ---------------------------------------------------------------- chu giao dien
export function chu(bang, lang, ten, bien = {}) {
  const s = (bang[lang] && bang[lang][ten]) || (bang.vi && bang.vi[ten]) || ten
  return s.replace(/\{(\w+)\}/g, (m, k) => (k in bien ? String(bien[k]) : m))
}

export function nhan(x, lang) {
  if (!x) return ''
  return x[lang] || x.vi || x.id || ''
}

// YAML dung **...** cho tu khoa -> doan {dam, chu}. App ve <strong> tung doan: khong dung innerHTML de chu tu
// server khong bao gio thanh HTML. Dau ** le (khong dong) giu nguyen la chu thuong.
export function tachDam(s) {
  const src = String(s == null ? '' : s)
  const out = []
  const re = /\*\*(.+?)\*\*/g
  let i = 0
  let m
  while ((m = re.exec(src)) !== null) {
    if (m.index > i) out.push({ dam: false, chu: src.slice(i, m.index) })
    out.push({ dam: true, chu: m[1] })
    i = re.lastIndex
  }
  if (i < src.length) out.push({ dam: false, chu: src.slice(i) })
  return out
}

// {item} trong cau repeat_for -> nhan muc dang hoi; split/join de nhan co ky tu dac biet ($&...) khong bi hieu nham
export function thayItem(text, nhanMuc) {
  return String(text == null ? '' : text).split('{item}').join(nhanMuc == null ? '' : String(nhanMuc))
}

// ---------------------------------------------------------------- san pham (§3)
export function sanPhamActive(dm) {
  return ((dm && dm.products) || []).filter((p) => p && p.active)
}

// Server dat product_default khi chi 1 san pham active; server cu (v1) khong co products -> null, khong gui product
export function sanPhamMacDinh(dm) {
  if (dm && dm.product_default) return dm.product_default
  const a = sanPhamActive(dm)
  return a.length === 1 ? a[0].id : null
}

export function canChonSanPham(dm) {
  return !sanPhamMacDinh(dm) && sanPhamActive(dm).length >= 2
}

// ---------------------------------------------------------------- cau hoi -> buoc
export function timCau(questions, id) {
  return (questions || []).find((q) => q.id === id) || null
}

// rank lay lua chon tu cau pick_list (options_from = id cau), khong phai "fixed"
export function laRankDong(q) {
  return !!q && q.type === 'rank' && !!q.options_from && q.options_from !== 'fixed'
}

function laList(v) {
  return Array.isArray(v)
}

export function maxRank(q) {
  return Number.isInteger(q && q.max) && q.max > 0 ? q.max : RANK_MAX
}

// Lua chon cua cau rank: fixed -> options; dong -> cac muc cua cau pick_list nguoi do DA chon, theo thu tu items
export function luaChonRank(questions, q, answers) {
  if (!laRankDong(q)) return (q.options || []).map((o) => ({ id: o.id, label: o.label, note: o.note || null }))
  const p = timCau(questions, q.options_from)
  const chon = p ? answers[khoa(p.id)] : null
  if (!p || !laList(chon)) return []
  return (p.items || []).filter((x) => chon.includes(x.id)).map((x) => ({ id: x.id, label: x.label, note: null }))
}

// Nhan muc cua cau repeat_for: tim trong nguon cua cau rank (options neu fixed, items cua pick_list neu dong).
// Tim trong TOAN BO items chu khong chi muc da chon: doi ngon ngu / dang sua van ra dung nhan.
export function nhanMuc(questions, q, item) {
  const r = q && q.repeat_for ? timCau(questions, q.repeat_for) : null
  let kho = []
  if (r && laRankDong(r)) kho = (timCau(questions, r.options_from) || {}).items || []
  else if (r) kho = r.options || []
  const x = kho.find((o) => o.id === item)
  return x ? x.label : item || ''
}

// Cau bi bo qua: rank dong khi pick_list da tra loi RONG (hoac khong co pick_list nguon trong bo cau);
// repeat_for khi rank nguon bi bo qua / khong co. De quy co nho de YAML xep lung tung van dung.
function boQuaCua(questions, answers) {
  const nho = new Map()
  const bq = (q, sau = 0) => {
    if (nho.has(q.id)) return nho.get(q.id)
    let kq = false
    if (sau > 20) kq = true
    else if (laRankDong(q)) {
      const p = timCau(questions, q.options_from)
      const v = p ? answers[khoa(p.id)] : null
      kq = !p || (laList(v) && v.length === 0) || bq(p, sau + 1)
    } else if (q.repeat_for) {
      const r = timCau(questions, q.repeat_for)
      kq = !r || bq(r, sau + 1)
    }
    nho.set(q.id, kq)
    return kq
  }
  return bq
}

// Mo rong bo cau thanh buoc (mot man mot buoc). repeat_for: mot buoc cho moi muc da xep o cau rank nguon; rank
// chua tra loi -> giu cho du so muc toi da (max, khong qua so muc pick_list da chon) de tien do / thoi gian khong
// nhay. Buoc giu cho (cho: true) khong bao gio tinh la da tra loi.
export function moRong(questions, answers = {}) {
  const bq = boQuaCua(questions, answers)
  const steps = []
  for (const q of questions || []) {
    if (bq(q)) continue
    if (q.repeat_for) {
      const r = timCau(questions, q.repeat_for)
      const v = answers[khoa(r.id)]
      if (laList(v) && v.length) {
        for (const item of v) steps.push({ key: khoa(q.id, item), q, item })
      } else {
        let n = maxRank(r)
        if (laRankDong(r)) {
          const pv = answers[khoa(r.options_from)]
          if (laList(pv)) n = Math.min(n, pv.length)
        }
        for (let i = 0; i < n; i++) steps.push({ key: khoa(q.id, `?${i}`), q, item: null, cho: true })
      }
    } else {
      steps.push({ key: khoa(q.id), q, item: '' })
    }
  }
  return steps
}

// q -> moi cau phu thuoc (bac cau): pick_list -> rank dong -> repeat_for. Dung de xep hang doi gui lai.
export function phuThuoc(questions) {
  const con = {}
  for (const q of questions || []) {
    const cha = laRankDong(q) ? q.options_from : q.repeat_for || null
    if (cha) (con[cha] = con[cha] || []).push(q.id)
  }
  const out = {}
  for (const id of Object.keys(con)) {
    const thay = new Set()
    const hang = [...con[id]]
    while (hang.length) {
      const x = hang.shift()
      if (thay.has(x) || x === id) continue
      thay.add(x)
      for (const y of con[x] || []) hang.push(y)
    }
    out[id] = [...thay]
  }
  return out
}

// Luu mot cau -> bo dap an phu thuoc khong con hop le, DUNG luat server (§9, xoa day chuyen cung giao dich):
//   - rank dong: gia tri phai rong-khong va nam tron trong pick_list da luu, khong thi bo CA cau rank;
//   - repeat_for: item phai thuoc rank da luu, khong thi bo o do.
// Lap toi khi on dinh (bo rank -> bo tiep cac repeat cua no). Tra { answers moi, xoa: [khoa bi bo] }.
export function sauKhiLuu(questions, answers, key, value) {
  const moi = { ...answers, [key]: value }
  let doi = true
  while (doi) {
    doi = false
    for (const k of Object.keys(moi)) {
      const [qid, item] = tachKhoa(k)
      const q = timCau(questions, qid)
      if (!q) continue
      let hong = false
      if (q.repeat_for) {
        const rv = moi[khoa(q.repeat_for)]
        hong = !laList(rv) || !rv.includes(item)
      } else if (laRankDong(q)) {
        const pv = moi[khoa(q.options_from)]
        const v = moi[k]
        hong = !laList(pv) || !laList(v) || !v.length || !v.every((x) => pv.includes(x))
      }
      if (hong) {
        delete moi[k]
        doi = true
      }
    }
  }
  const xoa = Object.keys(answers).filter((k) => k !== key && !(k in moi))
  return { answers: moi, xoa }
}

export function daTraLoi(step, answers) {
  return !step.cho && Object.prototype.hasOwnProperty.call(answers, step.key)
}

export function demDaTraLoi(steps, answers) {
  return steps.filter((s) => daTraLoi(s, answers)).length
}

export function cauChuaTraLoi(steps, answers) {
  const i = steps.findIndex((s) => !daTraLoi(s, answers))
  return i < 0 ? steps.length : i
}

// soGiay: tong giay server tinh (so_giay, repeat_for x max) -> chia deu theo buoc
export function tienDo(steps, answers, soGiay) {
  const tong = steps.length
  const xong = demDaTraLoi(steps, answers)
  const con = tong - xong
  const g = Number.isFinite(soGiay) && soGiay > 0 ? soGiay : 0
  const phut = con && tong ? Math.max(1, Math.ceil((g * con) / tong / 60)) : 0
  return { xong, tong, con, phut, phanTram: tong ? Math.round((100 * xong) / tong) : 100 }
}

// Thanh tien do theo khoi A/B/C/D: moi khoi mot doan. trangThai: 'dang' (khoi cua buoc hien tai), 'xong' (moi buoc
// da tra loi), 'chua'. Khoi khong con buoc nao (bi loc het) van giu doan de 4 doan khong nhay; tong 0 -> 'xong'.
export function tienDoKhoi(steps, answers, blocks, viTri) {
  const hienTai = steps[viTri] ? steps[viTri].q.block : null
  const ds = (blocks && blocks.length ? blocks : [...new Set(steps.map((s) => s.q.block))].map((id) => ({ id, label: '' })))
  return ds.map((b) => {
    const cua = steps.filter((s) => s.q.block === b.id)
    const xong = demDaTraLoi(cua, answers)
    const tong = cua.length
    let trangThai = 'chua'
    if (b.id === hienTai) trangThai = 'dang'
    else if (xong === tong) trangThai = 'xong'
    return { id: b.id, label: b.label || '', tong, xong, trangThai, phanTram: tong ? Math.round((100 * xong) / tong) : 100 }
  })
}

// choice / scale: mot cham la xong -> tu sang cau sau; con lai can nut Tiep
export function tuDongSang(q) {
  return q.type === 'choice' || q.type === 'scale'
}

// ---------------------------------------------------------------- so (type number)
function lamTron(x) {
  return Math.round(x * 1e6) / 1e6
}

// Chuoi nguoi dung go -> so hoac null. Nhan dau phay thap phan (ban phim so tieng Viet / Han).
export function docSo(s) {
  if (typeof s === 'number') return Number.isFinite(s) ? s : null
  const t = String(s == null ? '' : s).trim().replace(',', '.')
  if (!t) return null
  const v = Number(t)
  return Number.isFinite(v) ? v : null
}

export function kepSo(v, q) {
  if (typeof v !== 'number' || !Number.isFinite(v)) return null
  let x = v
  if (Number.isFinite(q.min) && x < q.min) x = q.min
  if (Number.isFinite(q.max) && x > q.max) x = q.max
  return lamTron(x)
}

// Nut -/+: o dang trong -> "+" ra min+step, "-" ra min (0 phut / 0 lan la cau tra loi hop le, chi can mot cham)
export function buocSo(v, q, huong) {
  const step = Number.isFinite(q.step) && q.step > 0 ? q.step : 1
  const min = Number.isFinite(q.min) ? q.min : 0
  if (typeof v !== 'number' || !Number.isFinite(v)) return kepSo(huong > 0 ? min + step : min, q)
  return kepSo(v + (huong > 0 ? step : -step), q)
}

// ---------------------------------------------------------------- kiem gia tri truoc khi gui (giong luat server §9)
function khongTrung(v) {
  return new Set(v).size === v.length
}

// ds: lua chon cua cau rank (luaChonRank) — rank dong phu thuoc cau tra loi truoc nen App truyen vao
export function hopLe(q, v, ds = null) {
  switch (q.type) {
    case 'number':
      return typeof v === 'number' && Number.isFinite(v)
        && !(Number.isFinite(q.min) && v < q.min) && !(Number.isFinite(q.max) && v > q.max)
    case 'choice':
      return typeof v === 'string' && (q.options || []).some((o) => o.id === v)
    case 'multi':
      return laList(v) && v.length >= 1 && khongTrung(v) && v.every((x) => (q.options || []).some((o) => o.id === x))
    case 'scale': {
      const lo = Number.isInteger(q.min) ? q.min : 1
      const hi = Number.isInteger(q.max) ? q.max : 5
      return Number.isInteger(v) && v >= lo && v <= hi
    }
    case 'pick_list':
      return laList(v) && khongTrung(v) && v.every((x) => (q.items || []).some((o) => o.id === x))
    case 'rank': {
      const luaChon = ds || q.options || []
      return laList(v) && v.length >= 1 && v.length <= maxRank(q) && khongTrung(v)
        && v.every((x) => luaChon.some((o) => o.id === x))
    }
    case 'text':
      if (typeof v !== 'string' || v.length > MAX_TEXT) return false
      return q.required === false || v.trim() !== ''
    default:
      return false
  }
}

// Bat/tat mot lua chon trong danh sach; rank dung luon ham nay: thu tu trong mang = thu hang (bo mot muc thi cac
// muc sau don len)
export function batTat(ds, id, toiDa = Infinity) {
  const cu = Array.isArray(ds) ? ds : []
  if (cu.includes(id)) return cu.filter((x) => x !== id)
  if (cu.length >= toiDa) return cu
  return [...cu, id]
}

// B49b: bat/tat mot nha may (chon mot hoac ca hai). thuTu = id theo danh-muc (thu tu YAML): giu cung thu tu server
// luu ("TMS,DJVN") du bam DJVN truoc
export function boNhaMay(ds, id, thuTu = null) {
  const moi = batTat(ds, id)
  return Array.isArray(thuTu) ? thuTu.filter((x) => moi.includes(x)) : moi
}

// Doi ngon ngu: dap an theo id nen giu nguyen; chi dung lai buoc va dat lai vi tri theo khoa
export function doiNgonNgu(stepsCu, viTri, questionsMoi, answers) {
  const steps = moRong(questionsMoi, answers)
  const cu = stepsCu[viTri]
  let i = cu ? steps.findIndex((s) => s.key === cu.key) : -1
  if (i < 0) i = Math.min(viTri, steps.length)
  return { steps, viTri: i, answers }
}

export function dapAnTuServer(list) {
  const out = {}
  for (const a of list || []) out[khoa(a.question_id, a.item)] = a.value
  return out
}

// ---------------------------------------------------------------- phien (token chi o localStorage, khong tren URL)
export function docK(search) {
  const k = new URLSearchParams(search || '').get('k')
  return k ? k.trim() : ''
}

// B49b: link tron khong co k -> khoa phien / hang doi theo vong (round_id tu /danh-muc). Moi ham phien / hang doi
// ben duoi nhan tham so `k` la KHOA LUU nay (truoc day la link_key).
export function khoaVong(roundId) {
  return `r${roundId}`
}

const khoaPhien = (k) => `khaosat:phien:${k}`
const khoaHangDoi = (k) => `khaosat:hangdoi:${k}`

function docJson(store, ten, macDinh) {
  try {
    const s = store.getItem(ten)
    return s ? JSON.parse(s) : macDinh
  } catch {
    return macDinh
  }
}

export function docPhien(store, k) {
  const p = docJson(store, khoaPhien(k), null)
  return p && typeof p.token === 'string' && p.token ? p : null
}

export function luuPhien(store, k, phien) {
  store.setItem(khoaPhien(k), JSON.stringify(phien))
}

// Token het hieu luc (404/403): bo ca hang doi, gui lai chi nhan them 403/404
export function xoaPhien(store, k) {
  tamCua(store).delete(k)
  store.removeItem(khoaPhien(k))
  store.removeItem(khoaHangDoi(k))
}

// B49b: bai dang lam do luu theo link_key (ban truoc) -> chuyen sang khoa vong, ca hang doi chua gui, de nguoi mo
// lai link ?k= cu khong mat bai. true = da chuyen.
// Thu tu ghi: hang doi moi -> phien moi -> xoa khoa cu. Hang doi ghi TRUOC phien: bo nho day giua chung thi phien
// moi chua co, lan tai sau chuyen lai tu dau (truoc day phien moi da co nen khong chuyen nua, cau chua gui ket o
// khoa cu, App khong bao gio gui). Khoa vong da co phien:
//   - cung token: lan chuyen truoc da chep xong hang doi (hang doi ghi truoc phien) nhung dut o buoc xoa khoa cu
//     -> CHI xoa khoa cu. Khong gop lai: hang doi cu la ban da gui / da bi nguoi dung sua sau, gop lai se gui de
//     dap an moi;
//   - token khac (bai khac cua vong nay) -> khong dung, giu ca hai.
export function chuyenPhienCu(store, k, roundId) {
  if (!k || roundId === undefined || roundId === null) return false
  const moi = khoaVong(roundId)
  if (k === moi) return false
  const cu = docPhien(store, k)
  if (!cu) return false
  const daCo = docPhien(store, moi)
  if (daCo) {
    if (daCo.token !== cu.token) return false
    xoaPhien(store, k)
    return true
  }
  // khoa vong chua co phien -> hang doi o day (neu co) chi la ban chep do dang cua chinh hd -> ghi de
  const hd = docHangDoi(store, k)
  if (hd.length) ghiHangDoi(store, moi, hd)
  luuPhien(store, moi, cu)
  xoaPhien(store, k)
  return true
}

// ---------------------------------------------------------------- hang doi gui lai khi mat mang
// localStorage sua tay / ban cu / ghi do dang: phan tu khong phai body hop le thi bo, khong de nem o cho khac
function laBody(b) {
  return b !== null && typeof b === 'object' && !Array.isArray(b) && typeof b.question_id === 'string'
    && (b.item === undefined || typeof b.item === 'string')
}

// Ban tam trong bo nho khi ghi localStorage hong (QuotaExceededError): cau tra loi khong duoc mat. Moi ham hang doi
// doc ban tam truoc; lan ghi thanh cong sau ghi lai TOAN BO roi bo ban tam. Theo tung store (WeakMap) de test tach nhau.
const banTam = new WeakMap()

function tamCua(store) {
  let m = banTam.get(store)
  if (!m) {
    m = new Map()
    banTam.set(store, m)
  }
  return m
}

// true = con cau tra loi chi nam trong bo nho (chua ghi duoc xuong localStorage)
export function coBanTam(store, k) {
  return tamCua(store).has(k)
}

export function docHangDoi(store, k) {
  const tam = tamCua(store)
  if (tam.has(k)) return tam.get(k).slice()
  const l = docJson(store, khoaHangDoi(k), [])
  return Array.isArray(l) ? l.filter(laBody) : []
}

function ghiHangDoi(store, k, l) {
  const tam = tamCua(store)
  // giu ban tam TRUOC khi ghi: ghi nem thi ban moi nhat van con, loi van nem ra de App bao nguoi dung
  tam.set(k, l.slice())
  if (l.length) store.setItem(khoaHangDoi(k), JSON.stringify(l))
  else store.removeItem(khoaHangDoi(k))
  tam.delete(k)
}

// Cung (cau, item) chi giu ban moi nhat, THAY TAI CHO: dua xuong cuoi thi rank sua lai co the dung sau cau lap cua
// chinh no -> server 422. conCua = phuThuoc(questions): cau nguon (pick_list / rank) moi luu duoc chen truoc cau
// phu thuoc dau tien trong hang doi, vi server kiem rank / repeat_for theo cau nguon DA LUU. Cau phu thuoc con lai
// trong hang doi da duoc App loc cho hop le voi gia tri nguon moi (sauKhiLuu -> locHangDoi), nen dat nguon len
// truoc la dung.
export function themHangDoi(store, k, body, conCua = null) {
  const l = docHangDoi(store, k)
  const i = l.findIndex((b) => b.question_id === body.question_id && (b.item || '') === (body.item || ''))
  if (i >= 0) l[i] = body
  else l.push(body)
  const con = conCua && conCua[body.question_id]
  if (con && con.length) {
    const viTriNguon = l.findIndex((b) => b.question_id === body.question_id && (b.item || '') === (body.item || ''))
    const dauCon = l.findIndex((b) => con.includes(b.question_id))
    if (dauCon >= 0 && dauCon < viTriNguon) {
      l.splice(viTriNguon, 1)
      l.splice(dauCon, 0, body)
    }
  }
  ghiHangDoi(store, k, l)
  return l.length
}

export function locHangDoi(store, k, giu) {
  const l = docHangDoi(store, k)
  const m = l.filter(giu)
  ghiHangDoi(store, k, m)
  return m.length
}

// B46b: loi -> KHOA chu.json (khong phai cau da dich, khong phai `detail` tho cua server: detail la tieng Viet khong dau
// cho nguoi van hanh, co the lo ten truong / gia tri). App luu khoa trong state, dich luc hien -> doi ngon ngu khi
// dang bao loi van dung ngon ngu. 422/404/413... (gui lai van hong) -> macDinh cua tung man.
// B49b: 403 "chua mo vong" (link tron, chua co vong mo) chi SO KHOP ma de chon cau than thien — van khong hien detail.
export function khoaLoi(r, macDinh) {
  if (!r || r.loiMang || !r.status) return 'loi_mat_mang'
  if (r.status === 403) return r.data && r.data.detail === 'chua mo vong' ? 'loi_chua_mo_vong' : 'loi_link_sai'
  if (r.status === 429) return 'loi_qua_nhanh'
  if (r.status >= 500) return 'loi_may_chu'
  return macDinh
}

// Mat mang / server tam loi / qua tan suat -> gui lai sau; 4xx khac (422, 403...) gui lai van hong -> bo
export function nenGuiLai(r) {
  return !!r.loiMang || r.status === 0 || r.status === 429 || r.status >= 500
}

// gui(body) -> Promise<{ok, status, loiMang}>. Dung o loi can gui lai dau tien de giu thu tu.
export async function guiHangDoi(store, k, gui) {
  const l = docHangDoi(store, k)
  let daGui = 0
  const boQua = []
  let i = 0
  for (; i < l.length; i++) {
    const r = await gui(l[i])
    if (r.ok) daGui++
    else if (nenGuiLai(r)) break
    else boQua.push({ body: l[i], status: r.status })
  }
  const con = l.slice(i)
  ghiHangDoi(store, k, con)
  return { daGui, con: con.length, boQua }
}

// Mo lai trang khi con hang doi: dap an chua gui van tinh la da tra loi
export function gopHangDoi(answers, hangDoi) {
  const out = { ...answers }
  for (const b of hangDoi) out[khoa(b.question_id, b.item)] = b.value
  return out
}
