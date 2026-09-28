// Logic thuan cua giao dien khao sat (B46) — khong React, khong DOM, khong fetch: test bang `node --test`.
// localStorage duoc truyen vao duoi dang `store` (getItem/setItem/removeItem) de test dung bo nho gia.

export const LANGS = ['vi', 'en', 'ko']
// K1-CACH-LAY hoi lai cho tung cau trong top3; truoc khi chon top3 van dem 3 buoc cho de tien do khong nhay
export const LAP_TOP3 = 3
export const MAX_TEXT = 2000

export function khoa(qid, item = '') {
  return `${qid}|${item || ''}`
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

// ---------------------------------------------------------------- cau hoi -> buoc
export function cauPick3(questions) {
  return questions.find((q) => q.type === 'pick3') || null
}

// Lua chon K2-TOP3 = moi cau need3 nguoi do da thay (API chi nhan dung tap nay, options_from: need3_da_hien)
export function luaChonTop3(questions) {
  return questions.filter((q) => q.type === 'need3').map((q) => ({ id: q.id, label: q.text }))
}

export function layTop3(questions, answers) {
  const p = cauPick3(questions)
  const v = p ? answers[khoa(p.id)] : null
  return Array.isArray(v) && v.length ? v : null
}

export function moRong(questions, top3) {
  const steps = []
  for (const q of questions) {
    if (q.repeat_for === 'top3') {
      if (Array.isArray(top3) && top3.length) {
        for (const item of top3) steps.push({ key: khoa(q.id, item), q, item })
      } else {
        // cho giu cho: chua biet 3 cau nao nhung phai dem vao tong so buoc / thoi gian
        for (let i = 0; i < LAP_TOP3; i++) steps.push({ key: khoa(q.id, `?${i}`), q, item: null, cho: true })
      }
    } else {
      steps.push({ key: khoa(q.id), q, item: '' })
    }
  }
  return steps
}

export function nhanItem(questions, item) {
  const q = questions.find((x) => x.id === item)
  return q ? q.text : item || ''
}

export function daTraLoi(step, answers) {
  return !step.cho && Object.prototype.hasOwnProperty.call(answers, step.key)
}

export function cauChuaTraLoi(steps, answers) {
  const i = steps.findIndex((s) => !daTraLoi(s, answers))
  return i < 0 ? steps.length : i
}

// soGiay: tong giay server tinh (so_giay, K1 x3) -> chia deu theo buoc
export function tienDo(steps, answers, soGiay) {
  const tong = steps.length
  const xong = steps.filter((s) => daTraLoi(s, answers)).length
  const con = tong - xong
  const phut = con && tong ? Math.max(1, Math.ceil((soGiay * con) / tong / 60)) : 0
  return { xong, tong, con, phut, phanTram: tong ? Math.round((100 * xong) / tong) : 100 }
}

// need3 / scale5 / choice don: mot cham la xong -> tu sang cau sau; con lai can nut Tiep
export function tuDongSang(q) {
  return q.type === 'need3' || q.type === 'scale5' || (q.type === 'choice' && !q.multi)
}

export function hopLe(q, v) {
  if (q.type === 'pick3') return Array.isArray(v) && v.length >= 1 && v.length <= 3
  if (q.type === 'text') {
    if (typeof v !== 'string' || v.length > MAX_TEXT) return false
    return q.required === false || v.trim() !== ''
  }
  if (q.multi) return Array.isArray(v) && v.length >= 1
  if (q.type === 'scale5') return Number.isInteger(v) && v >= 1 && v <= 5
  return typeof v === 'string' && (q.options || []).some((o) => o.id === v)
}

// Bat/tat mot lua chon trong danh sach; pick3 gioi han 3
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

// API xoa o K1-CACH-LAY cua cau bi bo khoi top3 -> giao dien bo theo, roi dung lai cac buoc
export function sauKhiLuuTop3(questions, answers, top3) {
  const p = cauPick3(questions)
  const lap = new Set(questions.filter((q) => q.repeat_for === 'top3').map((q) => q.id))
  const moi = {}
  for (const [k, v] of Object.entries(answers)) {
    const [qid, item] = k.split('|')
    if (lap.has(qid) && !top3.includes(item)) continue
    moi[k] = v
  }
  if (p) moi[khoa(p.id)] = top3
  return { answers: moi, steps: moRong(questions, top3) }
}

// Doi ngon ngu: dap an theo id nen giu nguyen; chi dung lai buoc va dat lai vi tri theo khoa
export function doiNgonNgu(stepsCu, viTri, questionsMoi, answers) {
  const steps = moRong(questionsMoi, layTop3(questionsMoi, answers))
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

// Cung (cau, item) chi giu ban moi nhat, THAY TAI CHO: dua xuong cuoi thi K2-TOP3 sua lai co the dung sau K1 cua
// chinh no -> server 422 K1. pick3Id (id cau pick3): top3 moi chen truoc moi muc lap theo top3 (item != '' — chi
// cau repeat_for top3 co item), vi server chi nhan K1 co item nam trong top3 DA LUU.
export function themHangDoi(store, k, body, pick3Id = null) {
  const l = docHangDoi(store, k)
  const i = l.findIndex((b) => b.question_id === body.question_id && (b.item || '') === (body.item || ''))
  if (i >= 0) l[i] = body
  else l.push(body)
  if (pick3Id && body.question_id === pick3Id) {
    const viTriTop3 = l.findIndex((b) => b.question_id === pick3Id)
    const dauLap = l.findIndex((b) => (b.item || '') !== '')
    if (dauLap >= 0 && dauLap < viTriTop3) {
      l.splice(viTriTop3, 1)
      l.splice(dauLap, 0, body)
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
