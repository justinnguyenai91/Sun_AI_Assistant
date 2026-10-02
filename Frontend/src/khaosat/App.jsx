// Giao dien khao sat Sun (B46, v2 B50). Mot man mot cau, mobile-first. Logic thuan nam o logic.js (co test).
// Moi duong API la TUONG DOI ("cau-hoi?..."): chay duoc ca o goc lan sau reverse proxy /khaosat/ (xem Khaosat/api.py).
// Hop dong API: docs/khao-sat-v2.md §9 (v3: §12 — exclusive, show_if, rank.min, Ve man gui, bao cau bi tu choi).
import { Fragment, useCallback, useEffect, useRef, useState } from 'react'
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

// Chu tu server co **dam** -> <strong>; khong dung innerHTML (chu server khong bao gio thanh HTML)
function ChuDam({ text }) {
  return L.tachDam(text).map((d, i) => (d.dam ? <strong key={i}>{d.chu}</strong> : <span key={i}>{d.chu}</span>))
}

// Mot lua chon dang the. dau: 'tron' (chon mot), 'vuong' (chon nhieu), 'so' (xep hang, hien thu tu)
function TheLua({ chon, dau, huyHieu, onClick, children, phu, rieng }) {
  return (
    <button type="button" className={'ks-lua' + (chon ? ' ks-chon' : '') + (rieng ? ' ks-lua-rieng' : '')}
      aria-pressed={!!chon} onClick={onClick}>
      <span className={'ks-dau-lua ks-dau-' + dau} aria-hidden="true">{huyHieu || ''}</span>
      <span className="ks-lua-chu">{children}</span>
      {phu && <span className="ks-lua-phu">{phu}</span>}
    </button>
  )
}

function ChonNgonNgu({ lang, onDoi, t }) {
  return (
    <div className="ks-ngonngu" role="group" aria-label={t('ngon_ngu')}>
      {L.LANGS.map((lg) => (
        <button key={lg} type="button" className={'ks-lg' + (lg === lang ? ' ks-chon' : '')} aria-pressed={lg === lang}
          lang={lg} onClick={() => onDoi(lg)}>
          {lg.toUpperCase()}
        </button>
      ))}
    </div>
  )
}

function TienDo({ steps, answers, bo, viTri, choGui, t }) {
  const td = L.tienDo(steps, answers, bo.so_giay)
  const khoi = L.tienDoKhoi(steps, answers, bo.blocks, viTri)
  return (
    <section className="ks-tiendo" aria-label={t('tien_do')}>
      <ol className="ks-doan">
        {khoi.map((k) => (
          <li key={k.id} className={'ks-doan-' + k.trangThai} aria-current={k.trangThai === 'dang' ? 'step' : undefined}>
            <span className="ks-doan-thanh"><span style={{ width: (k.trangThai === 'xong' ? 100 : k.phanTram) + '%' }} /></span>
            <span className="ks-doan-nhan"><b>{k.id}</b><span className="ks-doan-ten">{k.label}</span></span>
          </li>
        ))}
      </ol>
      <div className="ks-dem">
        <span>
          {t('cau_x_y', { a: Math.min(viTri + 1, td.tong), b: td.tong })}
          {td.phut > 0 && <> · {t('con_phut', { n: td.phut })}</>}
        </span>
        <span className={'ks-trangthai' + (choGui > 0 ? ' ks-cho' : '')} role="status">
          {choGui > 0 ? t('cho_gui', { n: choGui }) : t('tu_luu')}
        </span>
      </div>
    </section>
  )
}

function ManSanPham({ dm, lang, t, onChon }) {
  return (
    <section className="ks-the">
      <h2 className="ks-cau">{t('chon_san_pham')}</h2>
      <p className="ks-goiy">{t('chon_san_pham_goi_y')}</p>
      <div className="ks-cot">
        {L.sanPhamActive(dm).map((p) => (
          <button key={p.id} type="button" className="ks-sanpham" onClick={() => onChon(p.id)}>
            <span className="ks-sanpham-ten">{L.nhan(p, lang)}</span>
            <span className="ks-sanpham-mui" aria-hidden="true" />
          </button>
        ))}
      </div>
    </section>
  )
}

// B50b (§10.1): meta.intro la chuoi co '## ', '- ', dong trong, '**' -> dung phan tu React tu L.phanTichGioiThieu
function NoiDungGioiThieu({ text }) {
  return L.phanTichGioiThieu(text).map((k, i) => {
    if (k.loai === 'tieu_de') return <h3 key={i} className="ks-gt-muc"><ChuDam text={k.chu} /></h3>
    if (k.loai === 'ds') {
      return (
        <ul key={i} className="ks-gt-ds">
          {k.muc.map((m, j) => <li key={j}><ChuDam text={m} /></li>)}
        </ul>
      )
    }
    return <p key={i} className="ks-gt-doan"><ChuDam text={k.chu} /></p>
  })
}

const KHOI_GT = [['A', 'khoi_a'], ['B', 'khoi_b'], ['C', 'khoi_c'], ['D', 'khoi_d']]

// B50c (§11.2): bo icon co dinh cua meta.gioi_thieu — tu ve tren luoi 24x24, net theo currentColor (khong font / anh
// ngoai). Ten la (YAML sua tay lot validator) -> o tron trong, khong vo trang.
const HINH = {
  dong_ho: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /></>,
  phan: <><rect x="4" y="4" width="7" height="7" rx="1.5" /><rect x="13" y="4" width="7" height="7" rx="1.5" />
    <rect x="4" y="13" width="7" height="7" rx="1.5" /><rect x="13" y="13" width="7" height="7" rx="1.5" /></>,
  tim: <><circle cx="10.5" cy="10.5" r="6" /><path d="M15 15l5 5" /></>,
  tong_hop: <path d="M4 20h16M7 16.5v-5M12 16.5v-10M17 16.5v-7" />,
  hoi_dap: <><path d="M4 5.5h16v10.5H10l-4.5 3.5V16H4z" /><path d="M8.5 10.5h.01M12 10.5h.01M15.5 10.5h.01" /></>,
  nhanh: <path d="M13 3L5.5 13.5h5.5L10 21l8-10.5h-5.5z" />,
  lien_ket: <path d="M14 4h6v6M20 4l-8.5 8.5M18 14v6H4V6h6" />,
  muc_tieu: <><circle cx="12" cy="12" r="8.5" /><circle cx="12" cy="12" r="4.5" /><circle cx="12" cy="12" r="1" /></>,
  mui_ten: <path d="M4 17l5.5-5.5 4 4L20 9M15 9h5v5" />,
  kim_cuong: <path d="M7 4h10l4 5-9 11L3 9zM3 9h18M10 4l-2 5 4 11 4-11-2-5" />,
  chu_y: <><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5v5.5M12 16.5h.01" /></>,
  nguoi: <><circle cx="12" cy="8" r="3.8" /><path d="M4.5 20c.8-3.8 3.7-6 7.5-6s6.7 2.2 7.5 6" /></>,
  cam: <><circle cx="12" cy="12" r="8.5" /><path d="M6 6l12 12" /></>,
  tai_lieu: <path d="M6 3h8.5L19 7.5V21H6zM14 3v5h5M9 12.5h7M9 16.5h7" />,
  sun: <><circle cx="12" cy="12" r="4" /><path d="M12 2.5v2.5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M5.3 18.7l1.8-1.8M16.9 7.1l1.8-1.8" /></>,
  // noi bo giao dien (khong cho YAML chon): mui ten nut CTA / khung ket qua, dau > giua cac buoc
  _phai: <path d="M4 12h15M13 6l6 6-6 6" />,
  _cheo: <path d="M9 5l7 7-7 7" />,
}

function Icon({ ten }) {
  return (
    <svg className="ks-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor"
      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      {HINH[ten] || null}
    </svg>
  )
}

function TronIcon({ ten }) {
  return <span className="ks-gtm-tron" aria-hidden="true"><Icon ten={ten} /></span>
}

const BUOC_GT = ['A', 'B', 'C', 'D']

// B50c (§11.1): trang gioi thieu theo mau cua chu SP — hero + the minh hoa, luoi 4 the 01..04, dai CTA.
// Moi chu lay tu meta.gioi_thieu (chu SP sua YAML, khong sua ma); class ks-gtm boc mau rieng cua man nay.
function ManGioiThieuTrang({ g, onBatDau }) {
  const tieuDe = useRef(null)
  useEffect(() => {
    if (tieuDe.current) tieuDe.current.focus({ preventScroll: true })
  }, [])
  const [t1, t2, t3, t4] = g.the
  return (
    <article className="ks-gtm" aria-labelledby="ks-gtm-tieude">
      <header className="ks-gtm-hero">
        <div className="ks-gtm-hero-chu">
          <p className="ks-gtm-nhan">{g.nhan}</p>
          <h2 id="ks-gtm-tieude" className="ks-gtm-tieude" tabIndex={-1} ref={tieuDe}>{g.tieu_de}</h2>
          <p className="ks-gtm-phu">{g.phu_de}</p>
          <ul className="ks-gtm-meta">
            <li>
              <TronIcon ten="dong_ho" />
              <span className="ks-gtm-meta-chu"><span>{g.thoi_gian_nhan}</span><span><ChuDam text={g.thoi_gian} /></span></span>
            </li>
            <li>
              <TronIcon ten="phan" />
              <strong>{g.so_phan}</strong>
            </li>
          </ul>
        </div>
        <div className="ks-gtm-mock" aria-hidden="true">
          <div className="ks-gtm-mock-dau"><span className="ks-gtm-logo"><Icon ten="sun" /></span>Sun</div>
          <p className="ks-gtm-mock-hoi">{g.cau_mau}</p>
          <div className="ks-gtm-cot"><i /><i /><i /><i /></div>
        </div>
      </header>

      <div className="ks-gtm-luoi">
        <section className="ks-gtm-the" aria-labelledby="ks-gtm-t1">
          <span className="ks-gtm-so" aria-hidden="true">{t1.so}</span>
          <h3 id="ks-gtm-t1">{t1.tieu_de}</h3>
          <p className="ks-gtm-doan"><ChuDam text={t1.doan} /></p>
          <div className="ks-gtm-tn">
            <p className="ks-gtm-tn-tieude">{t1.tinh_nang_tieu_de}</p>
            <ul className="ks-gtm-tn-ds">
              {t1.tinh_nang.map((x, i) => (
                <li key={i}><span className="ks-gtm-tn-icon"><Icon ten={x.icon} /></span><ChuDam text={x.chu} /></li>
              ))}
            </ul>
          </div>
          <p className="ks-gtm-ghichu"><strong><ChuDam text={t1.ghi_chu_dam} /></strong><br /><ChuDam text={t1.ghi_chu} /></p>
        </section>

        <section className="ks-gtm-the" aria-labelledby="ks-gtm-t2">
          <span className="ks-gtm-so" aria-hidden="true">{t2.so}</span>
          <h3 id="ks-gtm-t2">{t2.tieu_de}</h3>
          <p className="ks-gtm-doan"><ChuDam text={t2.doan} /></p>
          <ul className="ks-gtm-dong">
            {t2.chu_de.map((x, i) => (
              <li key={i}>
                <TronIcon ten={x.icon} />
                <span><strong><ChuDam text={x.tieu_de} /></strong><span><ChuDam text={x.chu} /></span></span>
              </li>
            ))}
          </ul>
          <p className="ks-gtm-ketqua"><span className="ks-gtm-ketqua-mui"><Icon ten="_phai" /></span><span><ChuDam text={t2.ket_qua} /></span></p>
        </section>

        <section className="ks-gtm-the" aria-labelledby="ks-gtm-t3">
          <span className="ks-gtm-so" aria-hidden="true">{t3.so}</span>
          <h3 id="ks-gtm-t3">{t3.tieu_de}</h3>
          <p className="ks-gtm-doan"><ChuDam text={t3.doan} /></p>
          <ol className="ks-gtm-buoc">
            {t3.buoc.map((x, i) => (
              <li key={i}>
                <b>{BUOC_GT[i] || i + 1}</b>{x}
                {i < t3.buoc.length - 1 && <span className="ks-gtm-buoc-mui"><Icon ten="_cheo" /></span>}
              </li>
            ))}
          </ol>
          <p className="ks-gtm-tong"><Icon ten="dong_ho" /><span><ChuDam text={t3.tong_thoi_gian} /></span></p>
          <div className="ks-gtm-cach">
            <p className="ks-gtm-cach-tieude">{t3.cach_lam_tieu_de}</p>
            <ol>
              {t3.cach_lam.map((x, i) => <li key={i}><ChuDam text={x} /></li>)}
            </ol>
          </div>
        </section>

        <section className="ks-gtm-the" aria-labelledby="ks-gtm-t4">
          <span className="ks-gtm-so" aria-hidden="true">{t4.so}</span>
          <h3 id="ks-gtm-t4">{t4.tieu_de}</h3>
          <ul className="ks-gtm-dong ks-gtm-luuy">
            {t4.muc.map((x, i) => (
              <li key={i}>
                <TronIcon ten={x.icon} />
                <span><strong><ChuDam text={x.tieu_de} /></strong><span><ChuDam text={x.chu} /></span></span>
              </li>
            ))}
          </ul>
        </section>
      </div>

      <footer className="ks-gtm-cta">
        <div>
          <h3>{g.cta_tieu_de}</h3>
          <p>{g.cta_chu}</p>
        </div>
        <button type="button" className="ks-gtm-nut" onClick={onBatDau}>{g.cta_nut}<Icon ten="_phai" /></button>
      </footer>
    </article>
  )
}

// Co meta.gioi_thieu (§11.2) -> trang theo mau; khong co (YAML / API cu) -> ve intro chuoi nhu B50b
// phut: §12.4 thay {phut} con sot (backend thuong da thay san) bang so phut cua bo cau neu da tai, khong thi "~10"
function ManGioiThieu({ dm, lang, t, onBatDau, phut }) {
  const g = L.gioiThieuTrang(dm, lang, phut)
  if (g) return <ManGioiThieuTrang g={g} onBatDau={onBatDau} />
  return <ManGioiThieuCu dm={dm} lang={lang} t={t} onBatDau={onBatDau} phut={phut} />
}

function ManGioiThieuCu({ dm, lang, t, onBatDau, phut }) {
  const tieuDe = useRef(null)
  useEffect(() => {
    if (tieuDe.current) tieuDe.current.focus({ preventScroll: true })
  }, [])
  const gioiThieu = L.thayPhut((dm.intro && (dm.intro[lang] || dm.intro.vi)) || t('gioi_thieu'), phut)
  return (
    <section className="ks-the ks-gt">
      <p className="ks-muc">{t('gt_nhan')}</p>
      <h2 className="ks-gt-tieude" tabIndex={-1} ref={tieuDe}>{t('tieu_de')}</h2>
      <div className="ks-gt-phan">
        <p className="ks-gt-phan-nhan">{t('gt_bon_phan')}</p>
        <ol className="ks-gt-chip">
          {KHOI_GT.map(([id, ten]) => (
            <li key={id}><b>{id}</b><span>{t(ten)}</span></li>
          ))}
        </ol>
      </div>
      <div className="ks-gt-than">
        <NoiDungGioiThieu text={gioiThieu} />
      </div>
      <div className="ks-hanhdong">
        <span />
        <button type="button" className="ks-nut ks-chinh" onClick={onBatDau}>{t('bat_dau')}</button>
      </div>
    </section>
  )
}

// giu = ref o App: sang man Gioi thieu roi quay lai khong mat thong tin da nhap
function ManHoSo({ dm, lang, t, onBatDau, onXemGioiThieu, giu, dangGui, loi }) {
  const [name, setName] = useState(giu.current.name)
  const [jobTitle, setJobTitle] = useState(giu.current.jobTitle)
  const [level, setLevel] = useState(giu.current.level)
  // B49b: mot hoac ca hai nha may; thu tu theo danh-muc de gui dung thu tu server luu
  const [factories, setFactories] = useState(giu.current.factories)
  useEffect(() => {
    giu.current = { name, jobTitle, level, factories }
  }, [giu, name, jobTitle, level, factories])
  const thuTuNhaMay = dm.factories.map((x) => x.id)
  const du = name.trim() && jobTitle && level && factories.length >= 1
  return (
    <>
      <form
        className="ks-the"
        onSubmit={(e) => {
          e.preventDefault()
          if (du && !dangGui) onBatDau({ name: name.trim(), job_title: jobTitle, level, factories })
        }}
      >
        <div className="ks-hoso-dau">
          <h3 className="ks-muc">{t('ho_so')}</h3>
          <button type="button" className="ks-nut-chu" onClick={onXemGioiThieu}>{t('xem_gioi_thieu')}</button>
        </div>
        <label className="ks-nhan" htmlFor="ks-ten">{t('ho_ten')}</label>
        <input id="ks-ten" className="ks-o" value={name} maxLength={200} autoComplete="name"
          placeholder={t('ho_ten_goi_y')} onChange={(e) => setName(e.target.value)} />
        <label className="ks-nhan" htmlFor="ks-cv">{t('chuc_vu')}</label>
        <select id="ks-cv" className="ks-o" value={jobTitle} onChange={(e) => setJobTitle(e.target.value)}>
          <option value="">{t('chon_chuc_vu')}</option>
          {dm.job_titles.map((x) => <option key={x.id} value={x.id}>{L.nhan(x, lang)}</option>)}
        </select>
        <div className="ks-nhan" id="ks-cap">{t('cap_bac')}</div>
        <div className="ks-luoi" role="group" aria-labelledby="ks-cap">
          {dm.levels.map((x) => (
            <TheLua key={x.id} dau="tron" chon={level === x.id} onClick={() => setLevel(x.id)}>{L.nhan(x, lang)}</TheLua>
          ))}
        </div>
        <div className="ks-nhan" id="ks-nm">{t('nha_may')} <span className="ks-goiy">· {t('chon_nha_may')}</span></div>
        <div className="ks-luoi" role="group" aria-labelledby="ks-nm">
          {dm.factories.map((x) => (
            <TheLua key={x.id} dau="vuong" chon={factories.includes(x.id)}
              onClick={() => setFactories(L.boNhaMay(factories, x.id, thuTuNhaMay))}>{L.nhan(x, lang)}</TheLua>
          ))}
        </div>
        {loi && <p className="ks-loi" role="alert">{t(loi)}</p>}
        <div className="ks-hanhdong">
          <span />
          <button type="submit" className="ks-nut ks-chinh" disabled={!du || dangGui}>
            {dangGui ? t('dang_tai') : t('bat_dau')}
          </button>
        </div>
      </form>
    </>
  )
}

function macDinhNhap(q, dapAn) {
  if (dapAn !== undefined) return q.type === 'number' ? (dapAn === null ? '' : String(dapAn)) : dapAn
  if (q.type === 'text' || q.type === 'number') return ''
  if (q.type === 'multi' || q.type === 'pick_list' || q.type === 'rank') return []
  return null
}

// key = step.key o noi goi -> doi cau thi nhap lai tu dau (khong keo lua chon cau truoc sang)
// onVeGui (§12.4): chi co khi dang xem lai tu man xac nhan va moi buoc da co dap an (L.coNutVeGui)
function ManCau({ step, questions, answers, khoi, soTrongKhoi, tongKhoi, t, onTraLoi, onTiep, onQuayLai, onVeGui }) {
  const q = step.q
  const dapAn = answers[step.key]
  const [nhap, setNhap] = useState(() => macDinhNhap(q, dapAn))
  const tieuDe = useRef(null)
  const tuSang = L.tuDongSang(q)

  useEffect(() => {
    // doc man hinh / ban phim bat dau tu cau hoi moi; khong cuon (App tu cuon len dau)
    if (tieuDe.current) tieuDe.current.focus({ preventScroll: true })
  }, [])

  const dsRank = q.type === 'rank' ? L.luaChonRank(questions, q, answers) : null
  let giaTri = nhap
  if (q.type === 'number') giaTri = L.docSo(nhap)
  if (q.type === 'rank') giaTri = nhap.filter((x) => dsRank.some((o) => o.id === x))
  const hopLe = L.hopLe(q, giaTri, dsRank)

  const nhanItem = step.item ? L.nhanMuc(questions, q, step.item) : ''
  const nguon = q.repeat_for ? answers[L.khoa(q.repeat_for)] : null
  const hangItem = step.item && Array.isArray(nguon) ? nguon.indexOf(step.item) + 1 : 0

  let noiDung
  let nutTiep = t('tiep')
  if (q.type === 'number') {
    const doi = (huong) => setNhap(String(L.buocSo(giaTri, q, huong)))
    noiDung = (
      <>
        <div className="ks-so">
          <button type="button" className="ks-so-nut" aria-label={t('giam')} onClick={() => doi(-1)}>−</button>
          <div className="ks-so-o">
            <input id="ks-so" className="ks-o" inputMode="decimal" autoComplete="off" value={nhap}
              aria-label={t('nhap_so')} placeholder="—"
              onChange={(e) => setNhap(e.target.value.replace(/[^0-9.,]/g, ''))}
              onBlur={() => {
                const k = L.kepSo(giaTri, q)
                if (k !== null && k !== giaTri) setNhap(String(k))
              }} />
            {q.unit && <span className="ks-donvi">{q.unit}</span>}
          </div>
          <button type="button" className="ks-so-nut" aria-label={t('tang')} onClick={() => doi(1)}>+</button>
        </div>
        {Number.isFinite(q.min) && Number.isFinite(q.max) && (
          <p className="ks-goiy">{t('khoang_so', { min: q.min, max: q.max })}{q.unit ? ' ' + q.unit : ''}</p>
        )}
      </>
    )
  } else if (q.type === 'choice') {
    noiDung = (
      <div className="ks-cot">
        {(q.options || []).map((o) => (
          <TheLua key={o.id} dau="tron" chon={dapAn === o.id} onClick={() => onTraLoi(o.id)}>{o.label}</TheLua>
        ))}
      </div>
    )
  } else if (q.type === 'scale') {
    const lo = Number.isInteger(q.min) ? q.min : 1
    const hi = Number.isInteger(q.max) ? q.max : 5
    const diem = []
    for (let v = lo; v <= hi; v++) diem.push(v)
    noiDung = (
      <div className="ks-thang">
        <div className="ks-thang-hang" style={{ gridTemplateColumns: `repeat(${diem.length}, 1fr)` }}>
          {diem.map((v) => (
            <button key={v} type="button" className={'ks-thang-o' + (dapAn === v ? ' ks-chon' : '')} aria-pressed={dapAn === v}
              onClick={() => onTraLoi(v)}>{v}</button>
          ))}
        </div>
        <div className="ks-thang-nhan">
          <span>{q.min_label ? `${lo} = ${q.min_label}` : ''}</span>
          <span>{q.max_label ? `${hi} = ${q.max_label}` : ''}</span>
        </div>
      </div>
    )
  } else if (q.type === 'multi' || q.type === 'pick_list') {
    const ds = q.type === 'multi' ? q.options || [] : q.items || []
    if (q.type === 'pick_list' && !nhap.length) nutTiep = t('tiep_khong_chon')
    noiDung = (
      <>
        <p className="ks-goiy">
          {q.type === 'multi' ? t('chon_nhieu') : t('chon_danh_sach')}
          {nhap.length > 0 && <> · <b>{t('da_chon', { n: nhap.length })}</b></>}
        </p>
        <div className="ks-cot">
          {ds.map((o, i) => {
            // §12.2 exclusive ("Không cần"): tach khoi cac lua chon thuong bang mot duong ke, chon no bo het cai khac
            const rieng = q.type === 'multi' && !!o.exclusive
            return (
              <Fragment key={o.id}>
                {rieng && i > 0 && !ds[i - 1].exclusive && <div className="ks-ke" aria-hidden="true" />}
                <TheLua dau="vuong" chon={nhap.includes(o.id)} rieng={rieng}
                  onClick={() => setNhap(q.type === 'multi' ? L.chonNhieu(ds, nhap, o.id) : L.batTat(nhap, o.id))}
                  phu={q.type === 'pick_list' ? o.id : null}>{o.label}</TheLua>
              </Fragment>
            )
          })}
        </div>
      </>
    )
  } else if (q.type === 'rank') {
    const max = Math.min(L.maxRank(q), dsRank.length)
    // §12.2 rank.min: nut Tiep chi bat khi du (L.hopLe) — noi ro con thieu bao nhieu thay vi de nut xam khong ly do
    const du = L.canXep(q, dsRank.length)
    noiDung = (
      <>
        <p className="ks-goiy">
          {t('xep_hang_goi_y')}
          {du > 0 && <> {t('xep_du', { n: du })}</>} · <b>{t('da_xep', { n: giaTri.length, max })}</b>
        </p>
        <div className="ks-cot">
          {dsRank.map((o) => {
            const h = giaTri.indexOf(o.id)
            return (
              <TheLua key={o.id} dau="so" chon={h >= 0} huyHieu={h >= 0 ? String(h + 1) : ''} phu={o.note}
                onClick={() => setNhap(L.batTat(giaTri, o.id, max))}>{o.label}</TheLua>
            )
          })}
        </div>
      </>
    )
  } else if (q.type === 'text') {
    if (!nhap.trim()) nutTiep = t('bo_qua')
    noiDung = (
      <>
        {q.required === false && <p className="ks-goiy">{t('khong_bat_buoc')}</p>}
        <textarea className="ks-o ks-van" rows={5} maxLength={L.MAX_TEXT} value={nhap}
          aria-labelledby="ks-cau" onChange={(e) => setNhap(e.target.value)} />
      </>
    )
  }

  const giaTriGui = () => (q.type === 'number' ? L.kepSo(giaTri, q) : giaTri)
  const gui = () => {
    if (!hopLe) return
    onTraLoi(giaTriGui())
  }

  // Ve man gui: cau khong tu sang dang co thay doi hop le chua bam Tiep -> luu roi moi ve (khong mat cho vua sua);
  // khong doi gi / chua hop le -> chi ve, giu dap an cu
  const veGui = () => {
    if (!tuSang && hopLe && JSON.stringify(giaTriGui()) !== JSON.stringify(dapAn)) onTraLoi(giaTriGui(), true)
    else onVeGui()
  }

  const { cau, chuThich } = L.tachChuThich(q)

  return (
    <form className="ks-khung-cau" onSubmit={(e) => { e.preventDefault(); gui() }}>
      <article className="ks-the ks-the-cau">
        <div className="ks-cau-dau">
          {/* chi so trong khoi (khong phai id cau YAML): B3 lap 3 lan nen "B4" se nham voi id B4-... */}
          <span className="ks-ma">{khoi.id}{khoi.label ? ` · ${khoi.label}` : ''} · {soTrongKhoi}/{tongKhoi}</span>
          {hangItem > 0 && <span className="ks-chip">{t('uu_tien', { n: hangItem })}</span>}
          {onVeGui && <button type="button" className="ks-nut-chu ks-ve-gui" onClick={veGui}>{t('ve_man_gui')}</button>}
        </div>
        <h2 className="ks-cau" id="ks-cau" tabIndex={-1} ref={tieuDe}>
          <ChuDam text={L.thayItem(cau, nhanItem)} />
        </h2>
        {chuThich.length > 0 && (
          <div className="ks-chuthich">
            {chuThich.map((d, i) => <p key={i}><ChuDam text={L.thayItem(d, nhanItem)} /></p>)}
          </div>
        )}
        {noiDung}
      </article>
      <div className="ks-hanhdong">
        {onQuayLai ? <button type="button" className="ks-nut ks-phu" onClick={onQuayLai}>{t('quay_lai')}</button> : <span />}
        {/* B50b: cau tu sang da co dap an (xem lai) -> nut Tiep chi di tiep, khong gui lai; truoc day khong co nut
            nao nen nguoi xem lai ket o moi cau choice / scale (A3, A5, A6...) tru khi cham lai */}
        {!tuSang && <button type="submit" className="ks-nut ks-chinh" disabled={!hopLe}>{nutTiep}</button>}
        {tuSang && L.coNutTiep(q, dapAn) && (
          <button type="button" className="ks-nut ks-chinh" onClick={onTiep}>{t('tiep')}</button>
        )}
      </div>
    </form>
  )
}

// B50b (§10.3): man xac nhan gui — bang A-D, cau bat buoc con thieu (cham de nhay toi), Xem lai / Gui khao sat
// Mot dong cau trong danh sach cham-de-nhay (cau thieu / cau bi tu choi): "B · 3" + chu cau (bo chu thich)
function NutNhayCau({ x, steps, bo, onNhay }) {
  const so = steps.slice(0, x.viTri + 1).filter((s) => s.q.block === x.q.block).length
  const nhanItem = x.item ? L.nhanMuc(bo.questions, x.q, x.item) : ''
  return (
    <button type="button" className="ks-thieu-nut" onClick={() => onNhay(x.viTri)}>
      <span className="ks-ma">{x.q.block} · {so}</span>
      <span className="ks-thieu-chu"><ChuDam text={L.thayItem(L.tachChuThich(x.q).cau, nhanItem)} /></span>
    </button>
  )
}

// tuChoi (§12.4): cau server khong nhan (L.tuChoiCon) — hien rieng, nut chinh doi thanh "Van gui" de nop la co y
function ManXacNhan({ steps, answers, bo, t, onNhay, onXemLai, onGui, dangNop, loiNop, tuChoi }) {
  const tieuDe = useRef(null)
  useEffect(() => {
    if (tieuDe.current) tieuDe.current.focus({ preventScroll: true })
  }, [])
  const bang = L.tomTatGui(steps, answers, bo.blocks)
  const thieu = L.thieuBatBuoc(steps, answers)
  const biTuChoi = tuChoi.map((x) => ({ ...x, q: x.step.q }))
  return (
    <section className="ks-the ks-xacnhan">
      <h2 className="ks-cau" tabIndex={-1} ref={tieuDe}>{t('gui_tieu_de')}</h2>
      <p className="ks-goiy">{t('gui_goi_y')}</p>
      <table className="ks-bang">
        <thead>
          <tr><th scope="col">{t('gui_phan')}</th><th scope="col">{t('gui_da_tra_loi')}</th></tr>
        </thead>
        <tbody>
          {bang.map((k) => (
            <tr key={k.id} className={k.xong === k.tong ? 'ks-du' : ''}>
              <th scope="row"><b>{k.id}</b> {k.label}</th>
              <td>{k.xong}/{k.tong}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {thieu.length > 0 ? (
        <div className="ks-thieu">
          <p className="ks-thieu-nhan">{t('gui_thieu', { n: thieu.length })}</p>
          <ul>
            {thieu.map((x) => (
              <li key={x.key}><NutNhayCau x={x} steps={steps} bo={bo} onNhay={onNhay} /></li>
            ))}
          </ul>
        </div>
      ) : (
        <p className="ks-tongket">{t('gui_du')}</p>
      )}
      {biTuChoi.length > 0 && (
        <div className="ks-thieu ks-tuchoi">
          <p className="ks-thieu-nhan">{t('tu_choi_nhan', { n: biTuChoi.length })}</p>
          <ul>
            {biTuChoi.map((x) => (
              <li key={x.key}><NutNhayCau x={x} steps={steps} bo={bo} onNhay={onNhay} /></li>
            ))}
          </ul>
        </div>
      )}
      {loiNop && <p className="ks-loi" role="alert">{t(loiNop.khoa, { n: loiNop.n })}</p>}
      <div className="ks-hanhdong">
        <button type="button" className="ks-nut ks-phu" onClick={onXemLai}>{t('sua_lai')}</button>
        <button type="button" className="ks-nut ks-chinh" onClick={() => onGui(biTuChoi.length > 0)} disabled={dangNop}>
          {dangNop ? t('dang_gui') : t(biTuChoi.length > 0 ? 'gui_van' : 'gui_nut')}
        </button>
      </div>
    </section>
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
  const [sanPham, setSanPham] = useState(null)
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
  // B50b: null = chua nop; chuoi = da nop (submitted_at iso, '' khi chua biet gio)
  const [daNop, setDaNop] = useState(null)
  const [soDaTraLoi, setSoDaTraLoi] = useState(0)
  const [dangNop, setDangNop] = useState(false)
  const [loiNop, setLoiNop] = useState(null)
  // §12.4: da tung o man xac nhan -> cac man cau co nut tat "Ve man gui" (khi moi buoc da co dap an)
  const [xemLai, setXemLai] = useState(false)
  // §12.4: cau server tu choi (4xx khac 409), ref de ham tren chuoi luu doc ban moi nhat
  const [tuChoi, setTuChoi] = useState([])
  const tuChoiRef = useRef([])
  const datTuChoi = useCallback((ds) => {
    tuChoiRef.current = ds
    setTuChoi(ds)
  }, [])
  const nhapHoSo = useRef({ name: '', jobTitle: '', level: '', factories: [] })
  // token cho viec chay trong chuoi luu (409 -> doc gio nop), khong doc closure cu
  const tokenHienTai = useRef('')
  const klHienTai = useRef('')
  const chuoi = useRef(Promise.resolve())
  // Ban moi nhat cua (answers, steps, viTri) — ham async (doi ngon ngu) doc o day sau await, khong doc closure cu:
  // tra loi cau rank trong luc dang tai lai cau hoi khong duoc bi ghi de bang buoc cu (cau lap ket o buoc cho)
  const moiNhat = useRef({ answers: {}, steps: [], viTri: 0 })
  // cau nguon -> cau phu thuoc (L.phuThuoc): hang doi dat nguon truoc phu thuoc
  const conCua = useRef({})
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

  const taiCauHoi = useCallback(async (hs, lg, sp) => {
    const qp = sp ? `&product=${enc(sp)}` : ''
    return goi(`cau-hoi?${kq}job_title=${enc(hs.job_title)}&level=${enc(hs.level)}&lang=${enc(lg)}${qp}`)
  }, [kq])

  const vaoKhaoSat = useCallback(async (tok, hs, lg, ans, sp) => {
    const r = await taiCauHoi(hs, lg, sp)
    if (!r.ok) {
      setLoi(L.khoaLoi(r, 'loi_mat_mang'))
      setMan('loi')
      return
    }
    const st = L.moRong(r.data.questions, ans)
    const i = L.cauChuaTraLoi(st, ans)
    setToken(tok)
    tokenHienTai.current = tok
    setHoSo(hs)
    setBo(r.data)
    conCua.current = L.phuThuoc(r.data.questions)
    datBuoc({ answers: ans, steps: st, viTri: i })
    // da tra loi het nhung chua nop -> man xac nhan gui (khong con man "xong" truoc khi nop)
    setMan(i >= st.length ? 'xac-nhan' : 'cau')
  }, [taiCauHoi, datBuoc])

  // Da nop (POST /nop xong, hoac server tra 409 / GET /tra-loi co submitted_at): hang doi con lai chi nhan 409 -> bo;
  // giu phien de mo lai link thay man Cam on
  // doc khoa luu qua ref (khong phu thuoc kl): khoiDong goi ham nay ngay sau setKl, va khoiDong khong duoc doi theo
  // kl (useEffect [khoiDong] se tai lai trang)
  const xongNop = useCallback((sa, n) => {
    try {
      if (klHienTai.current) L.boHangDoi(store, klHienTai.current)
    } catch {
      // khong ghi duoc localStorage: vo hai, hang doi gui lai chi nhan 409
    }
    setChoGui(0)
    setLoiLuu('')
    setLoiNop(null)
    setDaNop(sa || '')
    const cur = moiNhat.current
    setSoDaTraLoi(Number.isInteger(n) ? n : L.demDaTraLoi(cur.steps, cur.answers))
    setMan('cam-on')
  }, [])

  // POST /tra-loi -> 409: bai da nop (tab khac / may khac) -> hoi gio nop roi sang man Cam on
  const daNopTuServer = useCallback(async () => {
    const b = await goi(`tra-loi?token=${enc(tokenHienTai.current)}`)
    const d = b.ok && b.data ? b.data : null
    xongNop(d && d.submitted_at, d && Array.isArray(d.answers) ? d.answers.length : undefined)
  }, [xongNop])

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
    const spMacDinh = L.sanPhamMacDinh(r.data)
    setSanPham(spMacDinh)
    const khoa = L.khoaVong(r.data.round_id)
    try {
      // bai dang lam do luu theo link_key (ban truoc B49b) -> sang khoa vong, khong mat bai
      L.chuyenPhienCu(store, k, r.data.round_id)
    } catch (e) {
      baoLoi(e)
    }
    setKl(khoa)
    klHienTai.current = khoa
    setChoGui(L.docHangDoi(store, khoa).length)
    const p = L.docPhien(store, khoa)
    if (p) {
      const b = await goi(`tra-loi?token=${enc(p.token)}`)
      if (b.ok && L.manMoDau(r.data, b.data) === 'cam-on') {
        // mo lai link sau khi nop: man Cam on "da gui luc ...", khong cho sua
        tokenHienTai.current = p.token
        if (L.LANGS.includes(p.lang)) setLang(p.lang)
        xongNop(b.data.submitted_at, Array.isArray(b.data.answers) ? b.data.answers.length : 0)
        return
      }
      if (b.ok) {
        // ban server cu chi co factory chuoi -> tach lai thanh list
        const fs = Array.isArray(b.data.factories) ? b.data.factories : String(b.data.factory || '').split(',').filter(Boolean)
        const hs = { name: b.data.name, job_title: b.data.job_title, level: b.data.level, factories: fs }
        const lg = L.LANGS.includes(p.lang) ? p.lang : b.data.lang
        const sp = b.data.product || spMacDinh
        setLang(lg)
        setSanPham(sp)
        await vaoKhaoSat(p.token, hs, lg, L.gopHangDoi(L.dapAnTuServer(b.data.answers), L.docHangDoi(store, khoa)), sp)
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
    // bai moi: (chon san pham neu >= 2 active) -> Gioi thieu -> Ho so
    setMan(L.manMoDau(r.data, null))
  }, [k, kq, vaoKhaoSat, baoLoi, xongNop])

  useEffect(() => {
    khoiDong()
  }, [khoiDong])

  const xaHangDoi = useCallback(() => noiChuoi(async () => {
    if (!kl || !L.docHangDoi(store, kl).length) return
    const r = await L.guiHangDoi(store, kl, guiTraLoi)
    setChoGui(r.con)
    if (r.boQua.some(L.laDaNop)) await daNopTuServer()
    else if (r.boQua.length) {
      setLoiLuu(L.khoaLoi(r.boQua[0], 'loi_luu'))
      datTuChoi(L.themTuChoi(tuChoiRef.current, r.boQua))
    }
  }), [kl, noiChuoi, daNopTuServer, datTuChoi])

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

  // Gui noi tiep (chuoi promise): cau nguon (pick_list / rank) phai toi server truoc cau phu thuoc, ke ca khi nguoi
  // dung bam nhanh
  const luu = useCallback((body) => noiChuoi(async () => {
    if (L.docHangDoi(store, kl).length) {
      L.themHangDoi(store, kl, body, conCua.current)
      const r = await L.guiHangDoi(store, kl, guiTraLoi)
      setChoGui(r.con)
      if (r.boQua.some(L.laDaNop)) await daNopTuServer()
      else if (r.boQua.length) {
        setLoiLuu(L.khoaLoi(r.boQua[0], 'loi_luu'))
        datTuChoi(L.themTuChoi(tuChoiRef.current, r.boQua))
      }
      return
    }
    const r = await guiTraLoi(body)
    if (r.ok) return
    if (L.laDaNop(r)) {
      // §10.2: bai da nop khong sua duoc -> coi nhu da nop, sang man Cam on
      await daNopTuServer()
    } else if (L.nenGuiLai(r)) {
      setChoGui(L.themHangDoi(store, kl, body, conCua.current))
    } else {
      setLoiLuu(L.khoaLoi(r, 'loi_luu'))
      datTuChoi(L.themTuChoi(tuChoiRef.current, [{ body, status: r.status }]))
    }
  }), [kl, noiChuoi, daNopTuServer, datTuChoi])

  const batDau = async (hs) => {
    setDangGui(true)
    setLoi('')
    // chi gui k khi URL co k: link tron de server chon vong mo sau cung
    const r = await goi('nguoi-tra-loi', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...(k ? { k } : {}), lang, ...(sanPham ? { product: sanPham } : {}), ...hs }),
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
    await vaoKhaoSat(r.data.token, hs, lang, {}, sanPham)
  }

  // veGui (§12.4): luu tu nut "Ve man gui" -> xong thi ve man xac nhan neu van tra loi het (doi B2 sinh cau B6 moi
  // thi di tiep nhu thuong)
  const traLoi = (value, veGui = false) => {
    const cur = moiNhat.current
    const s = cur.steps[cur.viTri]
    if (!s || s.cho) return
    setLoiLuu('')
    // tra loi lai cau tung bi server tu choi -> bo khoi danh sach; lan nay bi tu choi nua thi luu() them lai
    if (tuChoiRef.current.some((x) => x.key === s.key)) datTuChoi(L.boTuChoi(tuChoiRef.current, s.key))
    // khong gui k: server lay vong theo token (B49b)
    const body = { token, question_id: s.q.id, item: s.item || '', value }
    // sua pick_list / rank: bo dap an phu thuoc khong con hop le giong server (xoa day chuyen), dung lai buoc
    const r = L.sauKhiLuu(bo.questions, cur.answers, s.key, value)
    const st = L.moRong(bo.questions, r.answers)
    if (r.xoa.length) {
      // o phu thuoc da bi bo dang cho gui: server se tu choi (422) -> bo luon. Loc NOI TIEP tren chuoi luu (truoc
      // khi luu cau nguon) de khong dua voi mot lan xa hang doi dang chay
      const xoa = new Set(r.xoa)
      noiChuoi(() => { L.locHangDoi(store, kl, (b) => !xoa.has(L.khoa(b.question_id, b.item))) })
    }
    const i = st.findIndex((x) => x.key === s.key)
    const next = i >= 0 ? i + 1 : cur.viTri + 1
    datBuoc({ answers: r.answers, steps: st, viTri: next })
    luu(body)
    if (next >= st.length || (veGui && L.cauChuaTraLoi(st, r.answers) >= st.length)) setMan('xac-nhan')
    window.scrollTo(0, 0)
  }

  const veManGui = () => {
    setMan('xac-nhan')
    window.scrollTo(0, 0)
  }

  useEffect(() => {
    if (man === 'xac-nhan') setXemLai(true)
  }, [man])

  // Nut Tiep cua cau tu sang da co dap an: chi di tiep, khong gui lai (L.buocSau)
  const diTiep = () => {
    const b = L.buocSau(moiNhat.current.steps, moiNhat.current.viTri)
    datBuoc({ viTri: b.viTri })
    setMan(b.man)
    window.scrollTo(0, 0)
  }

  const quayLai = () => {
    const i = L.buocTruoc(moiNhat.current.viTri)
    if (i === null) return
    datBuoc({ viTri: i })
    window.scrollTo(0, 0)
  }

  const denCau = (i) => {
    datBuoc({ viTri: i })
    setLoiNop(null)
    setMan('cau')
    window.scrollTo(0, 0)
  }

  // §10.3: Gui — noi vao chuoi luu (doi moi lan luu dang chay), xa hang doi; con cau chua gui -> bao, khong goi /nop
  // §12.4 vanGui: nguoi dung da thay danh sach cau bi tu choi va bam "Van gui"; cau bi tu choi moi phat hien trong
  // lan xa hang doi nay van dung lai de bao (L.nopBai)
  const nop = async (vanGui = false) => {
    if (dangNop) return
    setDangNop(true)
    setLoiNop(null)
    let kq = null
    await noiChuoi(async () => {
      const cur = moiNhat.current
      kq = await L.nopBai(store, kl, guiTraLoi, () => goi('nop', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }),
      }), { tuChoi: L.tuChoiCon(tuChoiRef.current, cur.steps), vanGui })
      setChoGui(L.docHangDoi(store, kl).length)
    })
    setDangNop(false)
    if (!kq) setLoiNop({ khoa: 'loi_nop' })
    else if (kq.chuaGui) setLoiNop({ khoa: 'chua_gui_duoc', n: kq.chuaGui })
    else if (kq.tuChoi) {
      datTuChoi(kq.tuChoi.map(({ key, question_id, item, status }) => ({ key, question_id, item, status })))
      const n = L.tuChoiCon(kq.tuChoi, moiNhat.current.steps).length
      // chi bi tu choi o cau nay da an / da bo (khong con buoc) -> khong co gi de tra loi lai, hang doi da xa: nop tiep
      if (n === 0) return nop(vanGui)
      setLoiNop({ khoa: 'loi_tu_choi', n })
    }
    else if (kq.loi) setLoiNop({ khoa: kq.loi })
    else if (kq.submitted_at) xongNop(kq.submitted_at)
    // 409 trong hang doi: server da co bai nop nhung chua biet gio -> hoi lai
    else await daNopTuServer()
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
    const r = await taiCauHoi(hoSo, lg, sanPham)
    // bam doi ngon ngu lien tiep: chi ap ket qua cua lan bam cuoi
    if (!r.ok || lan !== lanDoiNgonNgu.current) return
    const cur = moiNhat.current
    const d = L.doiNgonNgu(cur.steps, cur.viTri, r.data.questions, cur.answers)
    setBo(r.data)
    datBuoc({ steps: d.steps, viTri: d.viTri })
  }

  let than
  if (man === 'tai') {
    than = <p className="ks-tai" role="status">{t('dang_tai')}</p>
  } else if (man === 'loi') {
    than = (
      <section className="ks-the">
        <p className="ks-loi" role="alert">{t(loi || 'loi_mat_mang')}</p>
        <div className="ks-hanhdong">
          <span />
          <button type="button" className="ks-nut ks-chinh" onClick={khoiDong}>{t('thu_lai')}</button>
        </div>
      </section>
    )
  } else if (man === 'san-pham') {
    than = <ManSanPham dm={dm} lang={lang} t={t} onChon={(sp) => { setSanPham(sp); setMan('gioi-thieu') }} />
  } else if (man === 'gioi-thieu') {
    than = (
      <ManGioiThieu dm={dm} lang={lang} t={t} phut={L.phutKhaoSat(bo)}
        onBatDau={() => { setMan('ho-so'); window.scrollTo(0, 0) }} />
    )
  } else if (man === 'ho-so') {
    than = (
      <ManHoSo dm={dm} lang={lang} t={t} onBatDau={batDau} giu={nhapHoSo} dangGui={dangGui} loi={loi}
        onXemGioiThieu={() => { setMan('gioi-thieu'); window.scrollTo(0, 0) }} />
    )
  } else if (man === 'xac-nhan') {
    than = (
      <ManXacNhan steps={steps} answers={answers} bo={bo} t={t} onNhay={denCau} onXemLai={() => denCau(0)}
        onGui={nop} dangNop={dangNop} loiNop={loiNop} tuChoi={L.tuChoiCon(tuChoi, steps)} />
    )
  } else if (man === 'cam-on') {
    // §10.3: da nop -> khong con nut sua
    const gio = L.gioNop(daNop, lang)
    than = (
      <section className="ks-the ks-xong">
        <span className="ks-tich" aria-hidden="true" />
        <h2 className="ks-cau">{t('cam_on_tieu_de')}</h2>
        <p>{t('cam_on')}</p>
        <p className="ks-tongket">{t('da_tra_loi', { n: soDaTraLoi })}</p>
        <p className="ks-goiy">{gio ? t('da_gui_luc', { t: gio }) : t('da_nop')}</p>
      </section>
    )
  } else {
    const s = steps[viTri]
    const khoi = (bo.blocks || []).find((b) => b.id === s.q.block) || { id: s.q.block, label: '' }
    const soTrongKhoi = steps.slice(0, viTri + 1).filter((x) => x.q.block === s.q.block).length
    const tongKhoi = steps.filter((x) => x.q.block === s.q.block).length
    than = (
      <>
        <TienDo steps={steps} answers={answers} bo={bo} viTri={viTri} choGui={choGui} t={t} />
        <ManCau key={s.key} step={s} questions={bo.questions} answers={answers} khoi={khoi} soTrongKhoi={soTrongKhoi} tongKhoi={tongKhoi}
          t={t} onTraLoi={traLoi} onTiep={diTiep} onQuayLai={L.buocTruoc(viTri) !== null ? quayLai : null}
          onVeGui={L.coNutVeGui(xemLai, steps, answers) ? veManGui : null} />
      </>
    )
  }

  // trang gioi thieu theo mau rong ~1100 px -> thanh dau rong theo, khong bi don vao cot 632 px o giua
  const rong = man === 'gioi-thieu' && !!L.gioiThieuTrang(dm, lang)

  return (
    <div className="ks-trang">
      <header className="ks-dau">
        <div className={'ks-dau-trong' + (rong ? ' ks-dau-rong' : '')}>
          <div className="ks-thuonghieu">
            <span className="ks-logo">Sun<span className="ks-logo-cham" aria-hidden="true"> · </span>Survey</span>
            <h1>{t('tieu_de')}</h1>
          </div>
          <ChonNgonNgu lang={lang} onDoi={doiNgonNgu} t={t} />
        </div>
      </header>
      {/* §11.1: chi trang gioi thieu theo mau rong ~1100 px; cac man cau hoi giu cot 632 px */}
      <main className={'ks-than' + (rong ? ' ks-than-rong' : '')}>
        {choGui > 0 && <p className="ks-bao ks-bao-canh" role="status">{t('cho_mang', { n: choGui })}</p>}
        {loiLuu && <p className="ks-bao ks-bao-loi" role="alert">{t(loiLuu)}</p>}
        {boNhoDay && <p className="ks-bao ks-bao-loi" role="alert">{t('bo_nho_day')}</p>}
        {than}
      </main>
    </div>
  )
}
