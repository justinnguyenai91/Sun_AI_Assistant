// Giao dien khao sat Sun (B46). Mot man mot cau, mobile-first. Logic thuan nam o logic.js (co test).
// Moi duong API la TUONG DOI ("cau-hoi?..."): chay duoc ca o goc lan sau reverse proxy /khaosat/ (xem Khaosat/api.py).
import { useCallback, useEffect, useRef, useState } from 'react'
import CHU from './chu.json'
import * as L from './logic.js'

const store = window.localStorage
const enc = encodeURIComponent

async function goi(path, opts) {
  try {
    const r = await fetch(path, opts)
    let data = null
    try {
      data = await r.json()
    } catch {
      data = null
    }
    return { ok: r.ok, status: r.status, data }
  } catch {
    return { ok: false, status: 0, loiMang: true, data: null }
  }
}

function guiTraLoi(body) {
  return goi('tra-loi', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
}

function NutLua({ chon, onClick, children }) {
  return (
    <button type="button" className={'ks-nut ks-lua' + (chon ? ' ks-chon' : '')} aria-pressed={!!chon} onClick={onClick}>
      {children}
    </button>
  )
}

function ChonNgonNgu({ lang, onDoi, t }) {
  return (
    <div className="ks-ngonngu" role="group" aria-label={t('ngon_ngu')}>
      {L.LANGS.map((lg) => (
        <button key={lg} type="button" className={'ks-lg' + (lg === lang ? ' ks-chon' : '')} onClick={() => onDoi(lg)}>
          {lg.toUpperCase()}
        </button>
      ))}
    </div>
  )
}

function ManHoSo({ dm, lang, t, onBatDau, dangGui, loi }) {
  const [name, setName] = useState('')
  const [jobTitle, setJobTitle] = useState('')
  const [level, setLevel] = useState('')
  // B49b: mot hoac ca hai nha may; thu tu theo danh-muc de gui dung thu tu server luu
  const [factories, setFactories] = useState([])
  const thuTuNhaMay = dm.factories.map((x) => x.id)
  const du = name.trim() && jobTitle && level && factories.length >= 1
  return (
    <form
      className="ks-the"
      onSubmit={(e) => {
        e.preventDefault()
        if (du && !dangGui) onBatDau({ name: name.trim(), job_title: jobTitle, level, factories })
      }}
    >
      <p className="ks-gioithieu">{t('gioi_thieu')}</p>
      <label className="ks-nhan" htmlFor="ks-ten">{t('ho_ten')}</label>
      <input id="ks-ten" className="ks-o" value={name} maxLength={200} autoComplete="name"
        placeholder={t('ho_ten_goi_y')} onChange={(e) => setName(e.target.value)} />
      <label className="ks-nhan" htmlFor="ks-cv">{t('chuc_vu')}</label>
      <select id="ks-cv" className="ks-o" value={jobTitle} onChange={(e) => setJobTitle(e.target.value)}>
        <option value="">{t('chon_chuc_vu')}</option>
        {dm.job_titles.map((x) => <option key={x.id} value={x.id}>{L.nhan(x, lang)}</option>)}
      </select>
      <div className="ks-nhan">{t('cap_bac')}</div>
      <div className="ks-luoi">
        {dm.levels.map((x) => (
          <NutLua key={x.id} chon={level === x.id} onClick={() => setLevel(x.id)}>{L.nhan(x, lang)}</NutLua>
        ))}
      </div>
      <div className="ks-nhan">{t('nha_may')}</div>
      <p className="ks-goiy">{t('chon_nha_may')}</p>
      <div className="ks-luoi">
        {dm.factories.map((x) => (
          <NutLua key={x.id} chon={factories.includes(x.id)}
            onClick={() => setFactories(L.boNhaMay(factories, x.id, thuTuNhaMay))}>{L.nhan(x, lang)}</NutLua>
        ))}
      </div>
      {loi && <p className="ks-loi">{t(loi)}</p>}
      <button type="submit" className="ks-nut ks-chinh" disabled={!du || dangGui}>
        {dangGui ? t('dang_tai') : t('bat_dau')}
      </button>
    </form>
  )
}

// key = step.key o noi goi -> doi cau thi nhap lai tu dau (khong keo lua chon cau truoc sang)
function ManCau({ step, questions, dapAn, lang, dm, t, onTraLoi }) {
  const q = step.q
  const macDinh = dapAn !== undefined ? dapAn : q.type === 'text' ? '' : q.multi || q.type === 'pick3' ? [] : null
  const [nhap, setNhap] = useState(macDinh)
  const tuSang = L.tuDongSang(q)
  const loiDan = q.type === 'need3' ? q.prompt || (dm.need3_prompt || {})[lang] : null

  let noiDung
  if (q.type === 'pick3') {
    const ds = L.luaChonTop3(questions)
    noiDung = (
      <>
        <p className="ks-goiy">{t('chon_toi_da_3', { n: nhap.length })}</p>
        <div className="ks-cot">
          {ds.map((o) => (
            <NutLua key={o.id} chon={nhap.includes(o.id)} onClick={() => setNhap(L.batTat(nhap, o.id, 3))}>{o.label}</NutLua>
          ))}
        </div>
      </>
    )
  } else if (q.type === 'text') {
    noiDung = (
      <>
        {q.required === false && <p className="ks-goiy">{t('khong_bat_buoc')}</p>}
        <textarea className="ks-o ks-van" rows={5} maxLength={L.MAX_TEXT} value={nhap}
          onChange={(e) => setNhap(e.target.value)} />
      </>
    )
  } else if (q.type === 'scale5') {
    noiDung = (
      <div className="ks-hang">
        {[1, 2, 3, 4, 5].map((v) => (
          <NutLua key={v} chon={dapAn === v} onClick={() => onTraLoi(v)}>{v}</NutLua>
        ))}
      </div>
    )
  } else if (tuSang) {
    noiDung = (
      <div className="ks-cot">
        {(q.options || []).map((o) => (
          <NutLua key={o.id} chon={dapAn === o.id} onClick={() => onTraLoi(o.id)}>{o.label}</NutLua>
        ))}
      </div>
    )
  } else {
    noiDung = (
      <>
        <p className="ks-goiy">{t('chon_nhieu')}</p>
        <div className="ks-cot">
          {(q.options || []).map((o) => (
            <NutLua key={o.id} chon={nhap.includes(o.id)} onClick={() => setNhap(L.batTat(nhap, o.id))}>{o.label}</NutLua>
          ))}
        </div>
      </>
    )
  }

  return (
    <div className="ks-the">
      {loiDan && <p className="ks-loidan">{loiDan}</p>}
      {step.item && (
        <div className="ks-item">
          <span className="ks-goiy">{t('voi_cau')}</span>
          <blockquote>{L.nhanItem(questions, step.item)}</blockquote>
        </div>
      )}
      <h2 className={q.type === 'need3' ? 'ks-cau ks-mau' : 'ks-cau'}>{q.type === 'need3' ? '“' + q.text + '”' : q.text}</h2>
      {noiDung}
      {!tuSang && (
        <button type="button" className="ks-nut ks-chinh" disabled={!L.hopLe(q, nhap)} onClick={() => onTraLoi(nhap)}>
          {q.type === 'text' && !nhap.trim() ? t('bo_qua') : t('tiep')}
        </button>
      )}
    </div>
  )
}

export default function App() {
  // B49b: k tuy chon — link tron vao vong mo sau cung; link cu ?k= van gui k
  const [k] = useState(() => L.docK(window.location.search))
  const kq = k ? `k=${enc(k)}&` : ''
  // Khoa luu localStorage theo vong (L.khoaVong), chi biet sau /danh-muc; '' = chua biet -> chua doc/ghi gi
  const [kl, setKl] = useState('')
  const [lang, setLang] = useState(() => {
    // phien cu (luu theo link_key) de hien dung ngon ngu ngay tu man tai; phien theo vong doc lai sau /danh-muc
    const p = k && L.docPhien(store, k)
    if (p && L.LANGS.includes(p.lang)) return p.lang
    const nav = (navigator.language || 'vi').slice(0, 2)
    return L.LANGS.includes(nav) ? nav : 'vi'
  })
  const [man, setMan] = useState('tai')
  // loi / loiLuu chi giu KHOA chu.json (L.khoaLoi), dich luc hien: doi ngon ngu khi dang bao loi van dung ngon ngu
  const [loi, setLoi] = useState('')
  const [dm, setDm] = useState(null)
  const [token, setToken] = useState('')
  const [hoSo, setHoSo] = useState(null)
  const [bo, setBo] = useState(null)
  const [answers, setAnswers] = useState({})
  const [steps, setSteps] = useState([])
  const [viTri, setViTri] = useState(0)
  const [choGui, setChoGui] = useState(0)
  const [loiLuu, setLoiLuu] = useState('')
  const [dangGui, setDangGui] = useState(false)
  const [boNhoDay, setBoNhoDay] = useState(false)
  const chuoi = useRef(Promise.resolve())
  // Ban moi nhat cua (answers, steps, viTri) — ham async (doi ngon ngu) doc o day sau await, khong doc closure cu:
  // tra loi K2-TOP3 trong luc dang tai lai cau hoi khong duoc bi ghi de bang buoc cu (K1 ket o buoc cho)
  const moiNhat = useRef({ answers: {}, steps: [], viTri: 0 })
  const pick3Id = useRef(null)
  const lanDoiNgonNgu = useRef(0)

  const datBuoc = useCallback((patch) => {
    moiNhat.current = { ...moiNhat.current, ...patch }
    if ('answers' in patch) setAnswers(patch.answers)
    if ('steps' in patch) setSteps(patch.steps)
    if ('viTri' in patch) setViTri(patch.viTri)
  }, [])

  // Moi viec tren chuoi luu deu co catch: mot lan loi (ke ca QuotaExceededError khi ghi localStorage) chi bao nguoi
  // dung, chuoi van song cho cac lan luu sau
  const baoLoi = useCallback((e) => {
    if (e && e.name === 'QuotaExceededError') setBoNhoDay(true)
    else setLoiLuu('loi_luu')
  }, [])

  const noiChuoi = useCallback((fn) => {
    // xong khong loi: bao "bo nho day" chi con khi van co cau tra loi chi nam trong bo nho (logic.js coBanTam)
    chuoi.current = chuoi.current.then(fn).then(() => setBoNhoDay(L.coBanTam(store, kl))).catch(baoLoi)
    return chuoi.current
  }, [baoLoi, kl])

  const t = useCallback((ten, bien) => L.chu(CHU, lang, ten, bien), [lang])

  useEffect(() => {
    document.documentElement.lang = lang
    document.title = L.chu(CHU, lang, 'tieu_de')
  }, [lang])

  const taiCauHoi = useCallback(async (hs, lg) => {
    return goi(`cau-hoi?${kq}job_title=${enc(hs.job_title)}&level=${enc(hs.level)}&lang=${enc(lg)}`)
  }, [kq])

  const vaoKhaoSat = useCallback(async (tok, hs, lg, ans) => {
    const r = await taiCauHoi(hs, lg)
    if (!r.ok) {
      setLoi(L.khoaLoi(r, 'loi_mat_mang'))
      setMan('loi')
      return
    }
    const st = L.moRong(r.data.questions, L.layTop3(r.data.questions, ans))
    const i = L.cauChuaTraLoi(st, ans)
    setToken(tok)
    setHoSo(hs)
    setBo(r.data)
    pick3Id.current = (L.cauPick3(r.data.questions) || {}).id || null
    datBuoc({ answers: ans, steps: st, viTri: i })
    setMan(i >= st.length ? 'xong' : 'cau')
  }, [taiCauHoi, datBuoc])

  const khoiDong = useCallback(async () => {
    setMan('tai')
    setLoi('')
    const r = await goi(`danh-muc?${kq}`)
    if (!r.ok) {
      setLoi(L.khoaLoi(r, 'loi_mat_mang'))
      setMan('loi')
      return
    }
    setDm(r.data)
    const khoa = L.khoaVong(r.data.round_id)
    try {
      // bai dang lam do luu theo link_key (ban truoc B49b) -> sang khoa vong, khong mat bai
      L.chuyenPhienCu(store, k, r.data.round_id)
    } catch (e) {
      baoLoi(e)
    }
    setKl(khoa)
    setChoGui(L.docHangDoi(store, khoa).length)
    const p = L.docPhien(store, khoa)
    if (p) {
      const b = await goi(`tra-loi?token=${enc(p.token)}`)
      if (b.ok) {
        // ban server cu chi co factory chuoi -> tach lai thanh list
        const fs = Array.isArray(b.data.factories) ? b.data.factories : String(b.data.factory || '').split(',').filter(Boolean)
        const hs = { name: b.data.name, job_title: b.data.job_title, level: b.data.level, factories: fs }
        const lg = L.LANGS.includes(p.lang) ? p.lang : b.data.lang
        setLang(lg)
        await vaoKhaoSat(p.token, hs, lg, L.gopHangDoi(L.dapAnTuServer(b.data.answers), L.docHangDoi(store, khoa)))
        return
      }
      if (b.status === 404 || b.status === 403) {
        // bai khong con (vong da dong / da xoa): lam lai tu man 1, bo hang doi cu
        L.xoaPhien(store, khoa)
        setChoGui(0)
      } else {
        setLoi(L.khoaLoi(b, 'loi_mat_mang'))
        setMan('loi')
        return
      }
    }
    setMan('ho-so')
  }, [k, kq, vaoKhaoSat, baoLoi])

  useEffect(() => {
    khoiDong()
  }, [khoiDong])

  const xaHangDoi = useCallback(() => noiChuoi(async () => {
    if (!kl || !L.docHangDoi(store, kl).length) return
    const r = await L.guiHangDoi(store, kl, guiTraLoi)
    setChoGui(r.con)
    if (r.boQua.length) setLoiLuu(L.khoaLoi(r.boQua[0], 'loi_luu'))
  }), [kl, noiChuoi])

  useEffect(() => {
    // mo lai trang khi con cau chua gui: gui ngay, khong doi 15 s
    if (kl && L.docHangDoi(store, kl).length) xaHangDoi()
    window.addEventListener('online', xaHangDoi)
    // su kien online khong dang tin tren moi dien thoai -> thu lai dinh ky khi con hang doi
    const h = window.setInterval(() => {
      if (kl && L.docHangDoi(store, kl).length) xaHangDoi()
    }, 15000)
    return () => {
      window.removeEventListener('online', xaHangDoi)
      window.clearInterval(h)
    }
  }, [kl, xaHangDoi])

  // Gui noi tiep (chuoi promise): K2-TOP3 phai toi server truoc K1-CACH-LAY, ke ca khi nguoi dung bam nhanh
  const luu = useCallback((body) => noiChuoi(async () => {
    if (L.docHangDoi(store, kl).length) {
      L.themHangDoi(store, kl, body, pick3Id.current)
      const r = await L.guiHangDoi(store, kl, guiTraLoi)
      setChoGui(r.con)
      if (r.boQua.length) setLoiLuu(L.khoaLoi(r.boQua[0], 'loi_luu'))
      return
    }
    const r = await guiTraLoi(body)
    if (r.ok) return
    if (L.nenGuiLai(r)) {
      setChoGui(L.themHangDoi(store, kl, body, pick3Id.current))
    } else {
      setLoiLuu(L.khoaLoi(r, 'loi_luu'))
    }
  }), [kl, noiChuoi])

  const batDau = async (hs) => {
    setDangGui(true)
    setLoi('')
    // chi gui k khi URL co k: link tron de server chon vong mo sau cung
    const r = await goi('nguoi-tra-loi', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...(k ? { k } : {}), lang, ...hs }),
    })
    setDangGui(false)
    if (!r.ok) {
      if (r.status === 403) {
        // link sai / vong vua dong / chua mo vong: man loi, co nut thu lai
        setLoi(L.khoaLoi(r, 'loi_link_sai'))
        setMan('loi')
      } else {
        setLoi(L.khoaLoi(r, 'loi_bat_dau'))
      }
      return
    }
    try {
      L.luuPhien(store, kl, { token: r.data.token, lang })
      setBoNhoDay(L.coBanTam(store, kl))
    } catch (e) {
      // khong ghi duoc token: van lam duoc trong phien nay, chi mat kha nang lam tiep sau khi dong trang
      baoLoi(e)
    }
    setLoi('')
    await vaoKhaoSat(r.data.token, hs, lang, {})
  }

  const traLoi = (value) => {
    const cur = moiNhat.current
    const s = cur.steps[cur.viTri]
    if (!s || s.cho) return
    setLoiLuu('')
    let ans = { ...cur.answers, [s.key]: value }
    let st = cur.steps
    // khong gui k: server lay vong theo token (B49b)
    const body = { token, question_id: s.q.id, item: s.item || '', value }
    if (s.q.type === 'pick3') {
      const r = L.sauKhiLuuTop3(bo.questions, ans, value)
      ans = r.answers
      st = r.steps
      // o K1 cua cau bi bo khoi top3 dang cho gui: server se tu choi (422) -> bo luon. Loc NOI TIEP tren chuoi luu
      // (truoc khi luu top3) de khong dua voi mot lan xa hang doi dang chay
      const lap = new Set(bo.questions.filter((q) => q.repeat_for === 'top3').map((q) => q.id))
      noiChuoi(() => { L.locHangDoi(store, kl, (b) => !lap.has(b.question_id) || value.includes(b.item)) })
    }
    const next = cur.viTri + 1
    datBuoc({ answers: ans, steps: st, viTri: next })
    luu(body)
    if (next >= st.length) setMan('xong')
    window.scrollTo(0, 0)
  }

  const doiNgonNgu = async (lg) => {
    if (lg === lang) return
    setLang(lg)
    try {
      const p = kl && L.docPhien(store, kl)
      if (p) {
        L.luuPhien(store, kl, { ...p, lang: lg })
        setBoNhoDay(L.coBanTam(store, kl))
      }
    } catch (e) {
      baoLoi(e)
    }
    if (!bo || !hoSo) return
    const lan = ++lanDoiNgonNgu.current
    const r = await taiCauHoi(hoSo, lg)
    // bam doi ngon ngu lien tiep: chi ap ket qua cua lan bam cuoi
    if (!r.ok || lan !== lanDoiNgonNgu.current) return
    const cur = moiNhat.current
    const d = L.doiNgonNgu(cur.steps, cur.viTri, r.data.questions, cur.answers)
    setBo(r.data)
    datBuoc({ steps: d.steps, viTri: d.viTri })
  }

  let than
  if (man === 'tai') {
    than = <p className="ks-giua">{t('dang_tai')}</p>
  } else if (man === 'loi') {
    than = (
      <div className="ks-the">
        <p className="ks-loi">{t(loi || 'loi_mat_mang')}</p>
        <button type="button" className="ks-nut ks-chinh" onClick={khoiDong}>{t('thu_lai')}</button>
      </div>
    )
  } else if (man === 'ho-so') {
    than = <ManHoSo dm={dm} lang={lang} t={t} onBatDau={batDau} dangGui={dangGui} loi={loi} />
  } else if (man === 'xong') {
    than = (
      <div className="ks-the ks-giua">
        <h2 className="ks-cau">{t('cam_on_tieu_de')}</h2>
        <p>{t('cam_on')}</p>
        <button type="button" className="ks-nut" onClick={() => { datBuoc({ viTri: 0 }); setMan('cau') }}>{t('sua_lai')}</button>
      </div>
    )
  } else {
    const s = steps[viTri]
    const td = L.tienDo(steps, answers, bo.so_giay)
    const khoi = (bo.blocks || []).find((b) => b.id === s.q.block)
    than = (
      <>
        <div className="ks-tiendo" aria-label={t('cau_x_y', { a: viTri + 1, b: td.tong })}>
          <div className="ks-thanh"><div style={{ width: td.phanTram + '%' }} /></div>
          <div className="ks-dem">
            <span>{t('cau_x_y', { a: viTri + 1, b: td.tong })}</span>
            {td.phut > 0 && <span>{t('con_phut', { n: td.phut })}</span>}
          </div>
        </div>
        {khoi && khoi.label && <p className="ks-khoi">{khoi.label}</p>}
        <ManCau key={s.key} step={s} questions={bo.questions} dapAn={answers[s.key]} lang={lang} dm={dm} t={t}
          onTraLoi={traLoi} />
        {viTri > 0 && (
          <button type="button" className="ks-nut ks-phu" onClick={() => datBuoc({ viTri: viTri - 1 })}>{t('quay_lai')}</button>
        )}
      </>
    )
  }

  return (
    <div className="ks-trang">
      <header className="ks-dau">
        <h1>{t('tieu_de')}</h1>
        <ChonNgonNgu lang={lang} onDoi={doiNgonNgu} t={t} />
      </header>
      {choGui > 0 && <p className="ks-canh">{t('cho_mang', { n: choGui })}</p>}
      {loiLuu && <p className="ks-loi">{t(loiLuu)}</p>}
      {boNhoDay && <p className="ks-loi">{t('bo_nho_day')}</p>}
      <main>{than}</main>
    </div>
  )
}
