// Logic thuan cua giao dien khao sat (B46, v2 B50) — khong React, khong DOM, khong fetch: test bang `node --test`.
// localStorage duoc truyen vao duoi dang `store` (getItem/setItem/removeItem) de test dung bo nho gia.
// Hop dong API: docs/khao-sat-v2.md §9 (v3: §12 — exclusive, show_if, rank.min).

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

// v3: chu thich dai cua cau (C7 "giai doan nay Sun chi doc...") ve DUOI cau hoi, chu nho. Backend co the gui o
// `hint` hoac de trong `text` sau dong dau tien -> nhan ca hai. Dong boc bang mot dau * / _ (nghieng kieu Markdown)
// bo dau boc: giao dien khong ve nghieng, de nguyen se lo ky tu * cho nguoi doc.
function boNghieng(d) {
  const m = /^([*_])([^*_].*[^*_]|[^*_])\1$/.exec(d)
  return m ? m[2] : d
}

export function tachChuThich(q) {
  const text = String((q && q.text) == null ? '' : q.text)
  const i = text.indexOf('\n')
  const cau = i < 0 ? text : text.slice(0, i).trim()
  const them = [i < 0 ? '' : text.slice(i + 1), q && q.hint != null ? String(q.hint) : '']
  const chuThich = them.join('\n').split(/\r?\n/).map((d) => boNghieng(d.trim())).filter(Boolean)
  return { cau, chuThich }
}

// §12.4 "khoang N phut" khong go tay: {phut} = so_giay cua bo cau (lam tron len phut). Man gioi thieu dung TRUOC khi
// co bo cau (can chuc vu / cap) -> chua tai thi "~10" (tran 10 phut cua v3).
export function phutKhaoSat(bo) {
  const g = bo && bo.so_giay
  return typeof g === 'number' && Number.isFinite(g) && g > 0 ? String(Math.ceil(g / 60)) : '~10'
}

export function thayPhut(s, phut) {
  return String(s == null ? '' : s).split('{phut}').join(phut == null ? '~10' : String(phut))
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

// v3 (§12.2) show_if {question, in}: dung khi dap an cau nguon nam trong `in` (nguon la list -> co phan tu nao nam
// trong `in`). Nguon chua tra loi -> sai: cau phu (C9) chi hien SAU khi nguoi dung chon C8, giong server khong nhan
// cau dang an. show_if hong khuon (khong phai object) -> coi nhu khong co dieu kien, khong giau cau vo co.
export function dieuKienDung(si, answers) {
  if (!laObject(si) || typeof si.question !== 'string') return true
  const v = answers[khoa(si.question)]
  const trong = Array.isArray(si.in) ? si.in : []
  if (laList(v)) return v.some((x) => trong.includes(x))
  return v !== undefined && trong.includes(v)
}

// Cau bi bo qua: rank dong khi pick_list da tra loi RONG (hoac khong co pick_list nguon trong bo cau);
// repeat_for khi rank nguon bi bo qua / khong co; show_if sai hoac cau nguon cua show_if dang bi an.
// De quy co nho de YAML xep lung tung van dung.
function boQuaCua(questions, answers) {
  const nho = new Map()
  const bq = (q, sau = 0) => {
    if (nho.has(q.id)) return nho.get(q.id)
    let kq = false
    const nguonSi = laObject(q.show_if) ? timCau(questions, q.show_if.question) : null
    if (sau > 20) kq = true
    else if (q.show_if && !dieuKienDung(q.show_if, answers)) kq = true
    else if (nguonSi && nguonSi !== q && bq(nguonSi, sau + 1)) kq = true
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

// q -> moi cau phu thuoc (bac cau): pick_list -> rank dong -> repeat_for, va cau nguon show_if -> cau phu. Dung de
// xep hang doi gui lai: server kiem show_if theo dap an nguon DA LUU nen nguon phai di truoc.
export function phuThuoc(questions) {
  const con = {}
  for (const q of questions || []) {
    const cha = [laRankDong(q) ? q.options_from : q.repeat_for || null,
      laObject(q.show_if) && typeof q.show_if.question === 'string' ? q.show_if.question : null]
    for (const c of cha) if (c && c !== q.id) (con[c] = con[c] || []).push(q.id)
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
//   - repeat_for: item phai thuoc rank da luu, khong thi bo o do;
//   - show_if (v3): dieu kien sai voi dap an nguon moi -> bo cau phu (server xoa cung giao dich).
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
      if (!hong && q.show_if) hong = !dieuKienDung(q.show_if, moi)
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

// B50b (§10): cau tu sang ma DA co dap an (xem lai) van phai co nut Tiep, neu khong nguoi dung ket o cau do tru khi
// cham lai. Cau khong tu sang luon co nut Tiep (nut gui gia tri dang nhap).
export function coNutTiep(q, dapAn) {
  return !tuDongSang(q) || dapAn !== undefined
}

// Nut Tiep cua cau tu sang da tra loi: chi di tiep, KHONG gui lai. Het buoc -> man xac nhan gui.
export function buocSau(steps, viTri) {
  const i = viTri + 1
  return i >= steps.length ? { viTri: steps.length, man: 'xac-nhan' } : { viTri: i, man: 'cau' }
}

// Quay lai: vi tri lien truoc, ke ca qua ranh gioi khoi (dau B -> cuoi A); cau dau tien -> khong quay duoc (null)
export function buocTruoc(viTri) {
  return viTri > 0 ? viTri - 1 : null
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
        && !(v.length > 1 && v.some((x) => idRieng(q.options).has(x)))
    case 'scale': {
      const lo = Number.isInteger(q.min) ? q.min : 1
      const hi = Number.isInteger(q.max) ? q.max : 5
      return Number.isInteger(v) && v >= lo && v <= hi
    }
    case 'pick_list':
      return laList(v) && khongTrung(v) && v.every((x) => (q.items || []).some((o) => o.id === x))
    case 'rank': {
      const luaChon = ds || q.options || []
      return laList(v) && v.length >= Math.max(1, canXep(q, luaChon.length)) && v.length <= maxRank(q) && khongTrung(v)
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

// v3 (§12.2) option.exclusive ("Không cần", "Không lo ngại gì"): cham no -> chi con no; cham lua chon khac khi dang
// chon no -> bo no. Server tra 422 neu gui ca hai nen giao dien khong de nguoi dung tao ra trang thai do.
function idRieng(options) {
  return new Set((options || []).filter((o) => o && o.exclusive).map((o) => o.id))
}

export function chonNhieu(options, ds, id) {
  const cu = Array.isArray(ds) ? ds : []
  if (cu.includes(id)) return cu.filter((x) => x !== id)
  const rieng = idRieng(options)
  if (rieng.has(id)) return [id]
  return [...cu.filter((x) => !rieng.has(x)), id]
}

// v3 (§12.2) rank.min: phai xep du min(min, so lua chon dang co) — B1 chi giu 2 cau thi xep 2 la du. Khong co min
// (v2) -> 0, hopLe van doi it nhat 1. Chan tren boi max de YAML min > max khong khoa nut Tiep mai mai.
export function canXep(q, soLuaChon) {
  if (!Number.isInteger(q && q.min) || q.min <= 0) return 0
  return Math.max(0, Math.min(q.min, soLuaChon, maxRank(q)))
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

// ---------------------------------------------------------------- B50b: gioi thieu, xac nhan gui, da nop (§10)
// meta.intro (§10.1) -> khoi de App dung phan tu React (khong innerHTML): '## ' tieu de, '- ' gach dau dong (lien tiep
// gop thanh mot danh sach), dong trong ngat doan, dong thuong lien tiep gop thanh mot doan. '**' de ChuDam xu ly.
export function phanTichGioiThieu(s) {
  const out = []
  let doan = null
  let ds = null
  const dong = () => {
    doan = null
    ds = null
  }
  for (const raw of String(s == null ? '' : s).split(/\r?\n/)) {
    const d = raw.trim()
    if (!d) {
      dong()
    } else if (d.startsWith('## ')) {
      dong()
      out.push({ loai: 'tieu_de', chu: d.slice(3).trim() })
    } else if (d.startsWith('- ')) {
      doan = null
      if (!ds) {
        ds = { loai: 'ds', muc: [] }
        out.push(ds)
      }
      ds.muc.push(d.slice(2).trim())
    } else {
      ds = null
      if (doan) doan.chu += ' ' + d
      else {
        doan = { loai: 'doan', chu: d }
        out.push(doan)
      }
    }
  }
  return out
}

// B50c (§11.2): gioi_thieu dang trang cua /danh-muc cho ngon ngu lang (thieu ban do -> ban vi). Tra null khi server
// khong gui (YAML chua co khoi nay / ban API cu) hoac sai khuon -> App ve intro cu thay vi vo trang. Chuan hoa moi o
// thanh chuoi / mang de App ve theo vi tri ma khong phai kiem tung truong.
const GT_CHU = ['nhan', 'tieu_de', 'phu_de', 'thoi_gian_nhan', 'thoi_gian', 'so_phan', 'cau_mau', 'cta_tieu_de',
  'cta_chu', 'cta_nut']

function laObject(x) {
  return x !== null && typeof x === 'object' && !Array.isArray(x)
}

export function gioiThieuTrang(dm, lang, phut = '~10') {
  const gt = dm && laObject(dm.gioi_thieu) ? dm.gioi_thieu : null
  if (!gt) return null
  // ban cua lang hong thi van con ban vi; chi lay khoa that cua gt (lang = '__proto__' / 'constructor' khong lot)
  const dung = (x) => laObject(x) && Array.isArray(x.the) && x.the.length === 4 && x.the.every(laObject)
  const g = [lang, 'vi'].map((lg) => (Object.prototype.hasOwnProperty.call(gt, lg) ? gt[lg] : null)).find(dung)
  if (!g) return null
  // moi o chu deu qua thayPhut: chu SP dat {phut} o bat ky dau (hero, the 03, CTA)
  const s = (x) => (x == null ? '' : thayPhut(x, phut))
  const ds = (x) => (Array.isArray(x) ? x : [])
  const muc = (x) => ds(x).filter(laObject).map((m) => ({ icon: s(m.icon), tieu_de: s(m.tieu_de), chu: s(m.chu) }))
  const out = {}
  for (const k of GT_CHU) out[k] = s(g[k])
  const [t1, t2, t3, t4] = g.the
  const chung = (t) => ({ so: s(t.so), tieu_de: s(t.tieu_de), doan: s(t.doan) })
  out.the = [
    { ...chung(t1), tinh_nang_tieu_de: s(t1.tinh_nang_tieu_de), tinh_nang: muc(t1.tinh_nang),
      ghi_chu_dam: s(t1.ghi_chu_dam), ghi_chu: s(t1.ghi_chu) },
    { ...chung(t2), chu_de: muc(t2.chu_de), ket_qua: s(t2.ket_qua) },
    { ...chung(t3), buoc: ds(t3.buoc).map(s), tong_thoi_gian: s(t3.tong_thoi_gian),
      cach_lam_tieu_de: s(t3.cach_lam_tieu_de), cach_lam: ds(t3.cach_lam).map(s) },
    { ...chung(t4), muc: muc(t4.muc) },
  ]
  return out
}

// Man dau sau /danh-muc. baiCu = body GET /tra-loi cua phien da luu (null = chua co bai):
//   da nop -> 'cam-on'; bai do -> 'bai-do' (App vao thang cau chua tra loi, BO QUA gioi thieu);
//   chua co bai -> chon san pham (>= 2 active) hoac 'gioi-thieu'.
export function manMoDau(dm, baiCu) {
  if (baiCu && baiCu.submitted_at) return 'cam-on'
  if (baiCu) return 'bai-do'
  return canChonSanPham(dm) ? 'san-pham' : 'gioi-thieu'
}

// Cau bat buoc (required khac false) chua co dap an. Bo buoc giu cho (rank nguon chua xep): nhay toi do khong tra
// loi duoc — chinh cau rank nguon da nam trong danh sach. Cau bi bo qua hop le khong co buoc nen tu khong tinh.
export function thieuBatBuoc(steps, answers) {
  const out = []
  steps.forEach((s, viTri) => {
    if (s.cho || s.q.required === false || daTraLoi(s, answers)) return
    out.push({ viTri, key: s.key, q: s.q, item: s.item })
  })
  return out
}

// Bang A-D cua man xac nhan: da tra loi / tong theo khoi (cung cach dem voi thanh tien do)
export function tomTatGui(steps, answers, blocks) {
  return tienDoKhoi(steps, answers, blocks, -1).map((k) => ({ id: k.id, label: k.label, xong: k.xong, tong: k.tong }))
}

// POST /tra-loi sau khi nop -> 409 (§10.2): bai da nop, App chuyen man Cam on
export function laDaNop(r) {
  return !!r && r.status === 409
}

// Gio nop cho nguoi doc (theo ngon ngu giao dien); iso hong / thieu -> '' (App an dong "da gui luc")
export function gioNop(iso, lang) {
  if (!iso || typeof iso !== 'string') return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  try {
    return d.toLocaleString(lang || 'vi', { dateStyle: 'medium', timeStyle: 'short' })
  } catch {
    return d.toISOString()
  }
}

// §12.4: cau server TU CHOI (4xx khac 409: 422 exclusive / rank thieu / cau dang an, 403...) da roi khoi hang doi ma
// server khong co dap an -> giu danh sach { key, question_id, item, status } de bao truoc khi nop, khong nop im lang.
// boQua = boQua cua guiHangDoi hoac [{ body, status }] cua mot lan gui thang.
export function themTuChoi(ds, boQua) {
  const out = (ds || []).slice()
  for (const b of boQua || []) {
    if (!b || !b.body || b.status === 409 || nenGuiLai(b)) continue
    const key = khoa(b.body.question_id, b.body.item)
    const i = out.findIndex((x) => x.key === key)
    const x = { key, question_id: b.body.question_id, item: b.body.item || '', status: b.status }
    if (i >= 0) out[i] = x
    else out.push(x)
  }
  return out
}

// Nguoi dung tra loi lai cau do -> bo khoi danh sach (lan gui moi bi tu choi nua thi themTuChoi them lai)
export function boTuChoi(ds, key) {
  return (ds || []).filter((x) => x.key !== key)
}

// Chi con cau co buoc that (khong giu cho): cau da bi an (show_if) / bo day chuyen thi khong tra loi lai duoc, bao
// no chi lam nguoi dung ket. viTri de man xac nhan nhay toi.
export function tuChoiCon(ds, steps) {
  const out = []
  for (const x of ds || []) {
    const viTri = (steps || []).findIndex((s) => !s.cho && s.key === x.key)
    if (viTri >= 0) out.push({ ...x, viTri, step: steps[viTri] })
  }
  return out
}

// §12.4 "Ve man gui": chi khi da qua man xac nhan (xem lai) va moi buoc deu co dap an — con buoc trong (doi B2 sinh
// cau B6 moi) thi nguoi dung phai di tiep, khong duoc tat qua.
export function coNutVeGui(xemLai, steps, answers) {
  return !!xemLai && (steps || []).length > 0 && cauChuaTraLoi(steps, answers) >= steps.length
}

// Bam Gui (§10.3): xa hang doi truoc; con cau chua gui duoc (mat mang) -> KHONG goi /nop, tra { chuaGui: n }.
// gui(body) nhu guiHangDoi; nop() -> Promise<{ok,status,data}> (POST /nop). opts (§12.4):
//   tuChoi: cau server da tu choi tu truoc (tuChoiCon cua App); vanGui: nguoi dung DA THAY danh sach va bam "Van gui".
// Ket qua:
//   { daNop: true, submitted_at, thieu }  — nop xong (hoac hang doi gap 409: server da co bai nop);
//   { chuaGui: n } ; { tuChoi: [...] } (KHONG goi /nop) ; { loi: khoa chu.json }.
// Lan xa hang doi nay moi phat hien cau bi tu choi -> luon dung lai de bao, ke ca vanGui (nguoi dung chua thay cau do).
export async function nopBai(store, k, gui, nop, opts = {}) {
  const tuChoi = Array.isArray(opts.tuChoi) ? opts.tuChoi : []
  if (docHangDoi(store, k).length) {
    const r = await guiHangDoi(store, k, gui)
    if (r.boQua.some((b) => b.status === 409)) {
      ghiHangDoi(store, k, [])
      return { daNop: true, submitted_at: null, thieu: [] }
    }
    if (r.con) return { chuaGui: r.con }
    const moi = themTuChoi([], r.boQua)
    if (moi.length) return { tuChoi: themTuChoi(tuChoi, r.boQua) }
  }
  if (tuChoi.length && !opts.vanGui) return { tuChoi }
  const r = await nop()
  if (r && r.ok) {
    const d = r.data || {}
    return { daNop: true, submitted_at: d.submitted_at || null, thieu: Array.isArray(d.thieu) ? d.thieu : [] }
  }
  return { loi: khoaLoi(r, 'loi_nop') }
}

// Da nop: hang doi con lai (neu co) chi nhan 409 -> bo, giu phien de mo lai link thay man Cam on
export function boHangDoi(store, k) {
  ghiHangDoi(store, k, [])
}
