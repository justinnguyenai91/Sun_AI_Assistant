# -*- coding: utf-8 -*-
"""B10b-2a — TRUY VET xuoi / nguoc tren graph thuc the kg_tt_* (core_98_kg_tt.sql, luat chu SP H16).

  * Nguoc: nhan SP (label_no) -> PO -> line / model -> TAP nhan vat tu / lo DA XUAT CHO PO -> vat tu -> NCC giao vat tu.
  * Xuoi : lo (lot_no) hoac nhan vat tu (label_no) -> PO da nhan xuat -> moi nhan SP cua cac PO do.

Thuan nhu hoi_sau: khong tu mo ket noi, nhan `run(sql, params)` cua nguoi goi (tham so $1..$n, tra danh sach dong,
moi dong la tuple cot theo thu tu SELECT; chuoi rong coi la NULL nhu psql -A). Moi tap / so trong ket qua deu tu SQL.

Vi sao tung buoc mot cau SQL (khong mot cau WITH dai): moi buoc co tran rieng va phai biet buoc nao bi cat; id cua
buoc truoc di vao buoc sau qua $n (bigint[]), khong noi chuoi.

Do chac (build_core.KG_TT_REL_DO_CHAC): nhan_sp -> po 'thang', po -> nhan_vt 'qua_po' = lo DA XUAT CHO PO, KHONG phai
lo lap vao dung con hang (cau tra loi phai noi "co the da dung"). NCC theo VAT TU (canh ncc_giao_vat_tu cua kg_edge),
KHONG theo lo: MES khong ghi lo nao cua NCC nao di vao nhan nao.

KHONG loc ngay: ngay nhan kg_tt (+7 gio, core_80) va kg_node (gio dia phuong) chua thong nhat (B10b-1a2).
"""
import datetime
import unicodedata

from app.dw import build_core as bc
from app.dw import load_raw as lr

V = bc.SUN_CORE_VIEW  # schema view gop hai nha may trong sun_core; test truyen schema khac

# Rel lay tu build_core (mot nguon) — sai ten rel thi SQL ra 0 dong im lang, nen rut tu hang so chu khong go tay
REL_SP_PO, REL_PO_VT, REL_VT_LA = (r[1] for r in bc.KG_TT_RELS)
REL_PO_LINE, REL_PO_MODEL, REL_NCC = "po_tren_line", "po_lam_model", "ncc_giao_vat_tu"
# Do chac cua canh danh muc (kg_edge) dung tren duong truy vet. po_tren_line / po_lam_model: cot cua chinh PO
# (fact_production_order) -> thang. NCC: suy tu nhap mua cua VAT TU, khong cua lo / nhan -> 'theo_vat_tu'.
DO_CHAC_DM = {REL_PO_LINE: "thang", REL_PO_MODEL: "thang", REL_NCC: "theo_vat_tu"}
GHI_CHU_QUA_PO = ("tap nhan / lo vat tu DA XUAT CHO PO (xuat san xuat), KHONG phai lo lap vao dung con hang nay — "
                  "chi noi 'co the da dung', khong noi 'da dung'")
GHI_CHU_NCC = "NCC theo vat tu, khong theo lo: NCC da tung giao VAT TU nay, khong biet lo nao cua NCC nao"
LY_DO_KHONG_PO = ("nhan SP khong co canh nhan_sp_thuoc_po trong kho: PO cua dot in serial khong nam trong "
                  "fact_production_order (PO DELETED / PO nha may khac / PO truoc go-live — DJVN) hoac dot in khong "
                  "ghi PO. Kho khong ghi ly do cu the cho tung nhan -> khong suy")

TRAN_MAC_DINH = 500
TRAN_TOI_DA = 5000
MA_DAI_TOI_DA = 100
# loai nut -> kieu khop cua dau vao xuoi (cot co dinh, khong tu nguoi dung)
_COT_TIM = {"label_no": "code", "lot_no": "lot_no"}


class TruyVetError(ValueError):
    pass


# ----------------------------------------------------------------------------- kiem dau vao
def _kiem_ma(v, ten):
    # Ma chi di qua $n -> chi chan kieu, rong, do dai, Cc (dieu khien) / Cs (surrogate le: driver bao loi giua chung).
    # KHONG strip / chuan hoa: ma that co the co khoang trang / NBSP (nhu model ' T66484C' cua hoi_sau) — khop dung
    # nguyen van, chuan hoa la viec cua kho.
    if not isinstance(v, str):
        raise TruyVetError("%s phai la chuoi: %r" % (ten, v))
    if v.strip() == "":
        raise TruyVetError("%s rong" % ten)
    if len(v) > MA_DAI_TOI_DA:
        raise TruyVetError("%s dai %d ky tu, toi da %d" % (ten, len(v), MA_DAI_TOI_DA))
    if any(unicodedata.category(c) in ("Cc", "Cs") for c in v):
        raise TruyVetError("%s co ky tu dieu khien / khong ma hoa duoc: %r" % (ten, v))
    return v


def kiem(factory, ma, ten="label_no", tran=TRAN_MAC_DINH):
    if not isinstance(factory, str) or factory not in lr.LIVE.values():
        raise TruyVetError("ma nha may la: %r (hop le: %s)" % (factory, ", ".join(sorted(lr.LIVE.values()))))
    _kiem_ma(ma, ten)
    # bool la con cua int; tran di vao LIMIT $n::int -> chan ca so qua lon
    if isinstance(tran, bool) or not isinstance(tran, int) or not 1 <= tran <= TRAN_TOI_DA:
        raise TruyVetError("tran phai la so nguyen 1..%d: %r" % (TRAN_TOI_DA, tran))
    return factory, ma, tran


# ----------------------------------------------------------------------------- doc gia tri
def _txt(v):
    if v is None:
        return None
    s = str(v)
    return None if s == "" else s


def _int(v):
    if v is None or v == "" or isinstance(v, bool):
        return None
    return int(v)


def _date(v):
    if v is None or v == "":
        return None
    if type(v) is datetime.date:
        return v
    if isinstance(v, datetime.datetime):
        return v.date()
    return datetime.date.fromisoformat(str(v)[:10])


# ----------------------------------------------------------------------------- SQL
# Moi bang deu loc `factory = $1` (id trung giua hai nha may — khoa la (nha may, loai, id)), moi LIMIT la $n.
# Tra nut kem (code, ...) qua LATERAL LIMIT 1: kg_*_node khong co UNIQUE, id lap trong raw khong duoc nhan doi dong.
def _nut_tt(v, loai, id_cot):
    return ("LEFT JOIN LATERAL (SELECT n.code, n.state, n.lot_no FROM {v}.kg_tt_node n WHERE n.factory = $1::text "
            "AND n.node_type = '{t}' AND n.node_id = {c} ORDER BY n.code, n.state, n.lot_no LIMIT 1) n ON true"
            ).format(v=v, t=loai, c=id_cot)


def _nut_dm(v, id_cot, loai_cot, bi_danh="d"):
    return ("LEFT JOIN LATERAL (SELECT x.code, x.name, x.state FROM {v}.kg_node x WHERE x.factory = $1::text "
            "AND x.node_type = {t} AND x.node_id = {c} ORDER BY x.code, x.name, x.state LIMIT 1) {b} ON true"
            ).format(v=v, t=loai_cot, c=id_cot, b=bi_danh)


def sql_tim_nhan(cot, v=V):
    """$1 factory, $2 node_type, $3 ma, $4 tran+1 -> (node_id, code, state, lot_no). `cot` 'code' | 'lot_no'."""
    if cot not in _COT_TIM.values():
        raise TruyVetError("cot tim la: %r" % (cot,))
    return ("SELECT DISTINCT ON (n.node_id) n.node_id, n.code, n.state, n.lot_no FROM {v}.kg_tt_node n "
            "WHERE n.factory = $1::text AND n.node_type = $2::text AND n.{c} = $3::text "
            "ORDER BY n.node_id, n.code, n.state, n.lot_no LIMIT $4::int").format(v=v, c=cot)


def sql_po_cua_nhan_sp(v=V):
    """$1 factory, $2 bigint[] id nhan SP, $3 tran+1 -> (po_id, nhan_sp_id, ngay_nhan)."""
    return ("SELECT e.dst_id, e.src_id, min(e.first_date) FROM {v}.kg_tt_edge e WHERE e.factory = $1::text "
            "AND e.src_type = 'nhan_sp' AND e.rel = '{r}' AND e.dst_type = 'po' AND e.src_id = ANY($2::bigint[]) "
            "GROUP BY 1, 2 ORDER BY 1, 2 LIMIT $3::int").format(v=v, r=REL_SP_PO)


def sql_po_cua_nhan_vt(v=V):
    """$1 factory, $2 bigint[] id nhan VT, $3 tran+1 -> (po_id, so_nhan_vt, so_luot_xuat, ngay_dau, ngay_cuoi).

    No early stop per PO (KHOAN-KG-TRUYVET-XUOI-V1): the PO is the OUTPUT of the GROUP BY and the
    input holds only material label ids, so there is no PO list to walk first. Finding the smallest
    PO with complete aggregates (count DISTINCT, sum, min/max) needs every edge of every material
    label, which is exactly this query. Kept as is."""
    return ("SELECT e.src_id, count(DISTINCT e.dst_id), sum(e.n_rows), min(e.first_date), max(e.last_date) "
            "FROM {v}.kg_tt_edge e WHERE e.factory = $1::text AND e.src_type = 'po' AND e.rel = '{r}' "
            "AND e.dst_type = 'nhan_vt' AND e.dst_id = ANY($2::bigint[]) GROUP BY 1 ORDER BY 1 LIMIT $3::int"
            ).format(v=v, r=REL_PO_VT)


def sql_po_info(v=V):
    """$1 factory, $2 bigint[] id PO -> (po_id, code, name, state); PO khong co trong kg_node -> code NULL."""
    return ("SELECT p.id, d.code, d.name, d.state FROM unnest($2::bigint[]) p(id) " + _nut_dm(v, "p.id", "'po'")
            + " ORDER BY 1")


def sql_po_dm(v=V):
    """$1 factory, $2 bigint[] id PO, $3 tran+1 -> (po_id, rel, dst_id, code, name, state) cho line / model."""
    return ("SELECT e.src_id, e.rel, e.dst_id, d.code, d.name, d.state FROM (SELECT DISTINCT e.src_id, e.rel, "
            "e.dst_type, e.dst_id FROM {v}.kg_edge e WHERE e.factory = $1::text AND e.src_type = 'po' "
            "AND ((e.rel = '{rl}' AND e.dst_type = 'line') OR (e.rel = '{rm}' AND e.dst_type = 'material')) "
            "AND e.src_id = ANY($2::bigint[])) e " + _nut_dm(v, "e.dst_id", "e.dst_type")
            + " ORDER BY 2, 1, 3 LIMIT $3::int").format(v=v, rl=REL_PO_LINE, rm=REL_PO_MODEL)


def sql_nhan_vt_cua_po(v=V):
    """$1 factory, $2 bigint[] id PO, $3 tran+1 -> (po_id, nhan_vt_id, code, lot_no, state, so_luot, ngay_dau,
    ngay_cuoi). so_luot = so LUOT xuat (n_rows), khong phai so luong.

    Early stop per PO like sql_nhan_sp_cua_po (KHOAN-KG-TRUYVET-XUOI-V1): POs are walked in
    ascending order and each one aggregates only its own edges (LATERAL, src_id = p.po); sum/min/max
    still group by (po, vt) when a pair has several edges. ORDER BY uses p.po (see the note on
    sql_nhan_sp_cua_po) so the planner picks Incremental Sort and stops once $3 rows are out."""
    return ("SELECT p.po, g.vt, n.code, n.lot_no, n.state, g.luot, g.d0, g.d1 FROM (SELECT DISTINCT p.id AS po "
            "FROM unnest($2::bigint[]) p(id) ORDER BY 1) p JOIN LATERAL (SELECT e.src_id AS po, "
            "e.dst_id AS vt, sum(e.n_rows) AS luot, min(e.first_date) AS d0, max(e.last_date) AS d1 "
            "FROM {v}.kg_tt_edge e WHERE e.factory = $1::text AND e.src_type = 'po' AND e.rel = '{r}' "
            "AND e.dst_type = 'nhan_vt' AND e.src_id = p.po GROUP BY 1, 2) g ON true "
            + _nut_tt(v, "nhan_vt", "g.vt") + " ORDER BY 1, 3, 2 LIMIT $3::int").format(v=v, r=REL_PO_VT)


def sql_vat_tu_cua_po(v=V):
    """$1 factory, $2 bigint[] id PO, $3 tran+1 -> (material_id, so_nhan_vt, code, name, state). Tinh tren MOI nhan
    da xuat cho PO (khong chi phan nhan da hien) -> tap vat tu day du ke ca khi buoc nhan VT bi cat.

    No early stop per PO (KHOAN-KG-TRUYVET-XUOI-V1): rows are ordered by material CODE, not by PO,
    so a later PO can contribute a material that sorts first and stopping at PO k would change the
    result. The 'every issued label' contract above also needs all POs aggregated. Kept as is."""
    return ("SELECT m.id, m.so, d.code, d.name, d.state FROM (SELECT l.dst_id AS id, count(DISTINCT l.src_id) AS so "
            "FROM {v}.kg_tt_edge l WHERE l.factory = $1::text AND l.src_type = 'nhan_vt' AND l.rel = '{rl}' "
            "AND l.dst_type = 'material' AND l.src_id IN (SELECT e.dst_id FROM {v}.kg_tt_edge e "
            "WHERE e.factory = $1::text AND e.src_type = 'po' AND e.rel = '{r}' AND e.dst_type = 'nhan_vt' "
            "AND e.src_id = ANY($2::bigint[])) GROUP BY 1) m " + _nut_dm(v, "m.id", "'material'")
            + " ORDER BY 3, 1 LIMIT $3::int").format(v=v, r=REL_PO_VT, rl=REL_VT_LA)


def sql_ncc_cua_vat_tu(v=V):
    """$1 factory, $2 bigint[] id vat tu, $3 tran+1 -> (material_id, partner_id, code, name, state, so_dong_nhap,
    ngay_dau, ngay_cuoi). so_dong_nhap = n_rows (so dong GR), khong phai so luong."""
    return ("SELECT e.mat, e.ncc, d.code, d.name, d.state, e.dong, e.d0, e.d1 FROM (SELECT e.dst_id AS mat, "
            "e.src_id AS ncc, sum(e.n_rows) AS dong, min(e.first_date) AS d0, max(e.last_date) AS d1 "
            "FROM {v}.kg_edge e WHERE e.factory = $1::text AND e.src_type = 'partner' AND e.rel = '{r}' "
            "AND e.dst_type = 'material' AND e.dst_id = ANY($2::bigint[]) GROUP BY 1, 2) e "
            + _nut_dm(v, "e.ncc", "'partner'") + " ORDER BY 1, 3, 2 LIMIT $3::int").format(v=v, r=REL_NCC)


def sql_nhan_sp_cua_po(v=V):
    """$1 factory, $2 bigint[] id PO, $3 tran+1 -> (po_id, nhan_sp_id, code, state, ngay_nhan).

    Early stop per PO (KHOAN-KG-TRUYVET-XUOI-V1): POs are walked in ascending order, each one
    aggregates only its own edges (LATERAL, dst_id = p.po), then ORDER BY po, code, sp stops once $3
    rows are out. Same result as the old query: min(first_date) still groups by (po, sp) when a pair
    has several edges; p.po = g.po by the lateral condition, so SELECT p.po stands for g.po. ORDER BY
    must use p.po (the column of the sorted PO list), not g.po: with g.po the planner does not know
    the column is sorted, picks a plain Sort and reads every edge of every PO before the LIMIT
    (fixture 84 PO / 62k edges: 12.6 s / 250218 buffers instead of 19.6 ms / 6058 with p.po,
    Incremental Sort)."""
    return ("SELECT p.po, g.sp, n.code, n.state, g.d0 FROM (SELECT DISTINCT p.id AS po "
            "FROM unnest($2::bigint[]) p(id) ORDER BY 1) p JOIN LATERAL (SELECT e.dst_id AS po, "
            "e.src_id AS sp, min(e.first_date) AS d0 FROM {v}.kg_tt_edge e WHERE e.factory = $1::text "
            "AND e.src_type = 'nhan_sp' AND e.rel = '{r}' AND e.dst_type = 'po' AND e.dst_id = p.po "
            "GROUP BY 1, 2) g ON true "
            + _nut_tt(v, "nhan_sp", "g.sp") + " ORDER BY 1, 3, 2 LIMIT $3::int").format(v=v, r=REL_SP_PO)


# ----------------------------------------------------------------------------- buoc
def _buoc(rows, tran, rel=None, do_chac=None, ghi_chu=None):
    # Lay tran + 1 dong: co dong thu tran + 1 la biet bi cat ma khong phai dem het (PO trung tam hang chuc nghin nhan)
    b = {"nut": rows[:tran], "bi_cat": len(rows) > tran, "tran": tran}
    if rel:
        b["rel"], b["do_chac"] = rel, do_chac
    if ghi_chu:
        b["ghi_chu"] = ghi_chu
    return b


def _tt(rel):
    return bc.KG_TT_REL_DO_CHAC[rel]


def _uniq(xs):
    return sorted({x for x in xs if x is not None})


def _po(factory, ids, tran, run, v):
    """Thong tin PO + (buoc line, buoc model) cua cac PO (ids da sap xep)."""
    info = {_int(r[0]): {"id": _int(r[0]), "code": _txt(r[1]), "name": _txt(r[2]), "state": _txt(r[3])}
            for r in run(sql_po_info(v), [factory, ids])}
    # Hai rel chung mot cau, tran chung 2 x tran (moi PO toi da mot line + mot model): bi cat thi ca hai buoc deu
    # danh dau cat — khong biet phan bi bo thuoc rel nao
    dm = [{"po_id": _int(r[0]), "rel": _txt(r[1]), "id": _int(r[2]), "code": _txt(r[3]), "name": _txt(r[4]),
           "state": _txt(r[5])} for r in run(sql_po_dm(v), [factory, ids, 2 * tran + 1])]
    cat = len(dm) > 2 * tran
    dm = dm[:2 * tran]
    ra = []
    for rel in (REL_PO_LINE, REL_PO_MODEL):
        b = _buoc([x for x in dm if x["rel"] == rel], 2 * tran, rel, DO_CHAC_DM[rel])
        b["bi_cat"], b["tran"] = cat, tran
        ra.append(b)
    return info, ra[0], ra[1]


def _goc(chieu, factory, ma, ten, tran):
    return {"chieu": chieu, "factory": factory, ten: ma, "tran": tran, "trang_thai": "ok", "ly_do": None,
            "ghi_chu": []}


def nguoc(factory, label_no, run, tran=TRAN_MAC_DINH, v=V):
    """Nhan SP -> PO -> line / model -> nhan VT / lo da xuat cho PO -> vat tu -> NCC (theo vat tu)."""
    factory, label_no, tran = kiem(factory, label_no, "label_no", tran)
    out = _goc("nguoc", factory, label_no, "label_no", tran)
    rows = run(sql_tim_nhan("code", v), [factory, "nhan_sp", label_no, tran + 1])
    sp = _buoc([{"id": _int(r[0]), "code": _txt(r[1]), "state": _txt(r[2])} for r in rows], tran)
    out["nhan_sp"] = sp
    if not sp["nut"]:
        out["trang_thai"] = "khong_tim_thay"
        # Chi xet CUNG nha may: nhan cua nha may kia khong duoc nhac toi (quyen theo nha may)
        vt = run(sql_tim_nhan("code", v), [factory, "nhan_vt", label_no, 1])
        out["ly_do"] = ("khong co nhan SP '%s' o %s" % (label_no, factory)
                        + ("; ma nay la nhan VAT TU — dung truy xuoi" if vt else ""))
        return out
    sp_ids = [x["id"] for x in sp["nut"]]
    if sp["bi_cat"]:
        out["ghi_chu"].append("ma nhan trung hon %d nut nhan SP, chi truy %d nut dau" % (tran, tran))
    rows = run(sql_po_cua_nhan_sp(v), [factory, sp_ids, tran + 1])
    po = _buoc([{"id": _int(r[0]), "nhan_sp_id": _int(r[1]), "ngay_nhan": _date(r[2])} for r in rows], tran,
               REL_SP_PO, _tt(REL_SP_PO))
    out["po"] = po
    co_po = {x["nhan_sp_id"] for x in po["nut"]}
    khong = [i for i in sp_ids if i not in co_po]
    if not po["nut"]:
        out["trang_thai"], out["ly_do"] = "khong_noi_duoc", LY_DO_KHONG_PO
        return out
    if khong and not po["bi_cat"]:
        out["ghi_chu"].append("%d nut nhan SP khong noi duoc PO (id %s): %s" % (len(khong), khong, LY_DO_KHONG_PO))
    po_ids = _uniq(x["id"] for x in po["nut"])
    info, out["line"], out["model"] = _po(factory, po_ids, tran, run, v)
    for x in po["nut"]:
        x.update({k: info.get(x["id"], {}).get(k) for k in ("code", "name", "state")})
    rows = run(sql_nhan_vt_cua_po(v), [factory, po_ids, tran + 1])
    vt = _buoc([{"po_id": _int(r[0]), "id": _int(r[1]), "code": _txt(r[2]), "lot_no": _txt(r[3]),
                 "state": _txt(r[4]), "so_luot_xuat": _int(r[5]), "ngay_dau": _date(r[6]), "ngay_cuoi": _date(r[7])}
                for r in rows], tran, REL_PO_VT, _tt(REL_PO_VT), GHI_CHU_QUA_PO)
    out["nhan_vt"] = vt
    out["lo"] = _uniq(x["lot_no"] for x in vt["nut"])
    out["lo_bi_cat"] = vt["bi_cat"]
    rows = run(sql_vat_tu_cua_po(v), [factory, po_ids, tran + 1])
    mat = _buoc([{"id": _int(r[0]), "so_nhan_vt": _int(r[1]), "code": _txt(r[2]), "name": _txt(r[3]),
                  "state": _txt(r[4])} for r in rows], tran, REL_VT_LA, _tt(REL_VT_LA))
    out["vat_tu"] = mat
    if not vt["nut"]:
        out["ghi_chu"].append("PO khong co nhan vat tu nao xuat cho san xuat trong kho")
    mat_ids = _uniq(x["id"] for x in mat["nut"])
    rows = run(sql_ncc_cua_vat_tu(v), [factory, mat_ids, tran + 1]) if mat_ids else []
    out["ncc"] = _buoc([{"material_id": _int(r[0]), "id": _int(r[1]), "code": _txt(r[2]), "name": _txt(r[3]),
                         "state": _txt(r[4]), "so_dong_nhap": _int(r[5]), "ngay_dau": _date(r[6]),
                         "ngay_cuoi": _date(r[7])} for r in rows], tran, REL_NCC, DO_CHAC_DM[REL_NCC], GHI_CHU_NCC)
    return out


def xuoi(factory, run, lot_no=None, label_no=None, tran=TRAN_MAC_DINH, v=V):
    """Lo (lot_no) HOAC nhan VT (label_no) -> PO da nhan xuat -> moi nhan SP cua cac PO do."""
    if (lot_no is None) == (label_no is None):
        raise TruyVetError("can dung mot trong lot_no / label_no: lot_no=%r label_no=%r" % (lot_no, label_no))
    ten, ma = ("lot_no", lot_no) if lot_no is not None else ("label_no", label_no)
    factory, ma, tran = kiem(factory, ma, ten, tran)
    out = _goc("xuoi", factory, ma, ten, tran)
    rows = run(sql_tim_nhan(_COT_TIM[ten], v), [factory, "nhan_vt", ma, tran + 1])
    vt = _buoc([{"id": _int(r[0]), "code": _txt(r[1]), "state": _txt(r[2]), "lot_no": _txt(r[3])} for r in rows], tran)
    out["nhan_vt"] = vt
    if not vt["nut"]:
        out["trang_thai"] = "khong_tim_thay"
        # kg_tt_node chi giu nhan VT DA XUAT cho PO noi duoc -> nhan / lo chua xuat cho san xuat cung ra day
        ly = "khong co nhan vat tu %s '%s' da xuat cho san xuat (PO noi duoc) o %s" % (ten, ma, factory)
        if ten == "label_no" and run(sql_tim_nhan("code", v), [factory, "nhan_sp", ma, 1]):
            ly += "; ma nay la nhan SP — dung truy nguoc"
        out["ly_do"] = ly
        return out
    if vt["bi_cat"]:
        out["ghi_chu"].append("%s khop hon %d nhan vat tu, chi truy %d nhan dau" % (ten, tran, tran))
    rows = run(sql_po_cua_nhan_vt(v), [factory, [x["id"] for x in vt["nut"]], tran + 1])
    po = _buoc([{"id": _int(r[0]), "so_nhan_vt": _int(r[1]), "so_luot_xuat": _int(r[2]), "ngay_dau": _date(r[3]),
                 "ngay_cuoi": _date(r[4])} for r in rows], tran, REL_PO_VT, _tt(REL_PO_VT), GHI_CHU_QUA_PO)
    out["po"] = po
    if not po["nut"]:
        # Nut nhan_vt chi sinh tu dong xuat da thanh canh -> khong co canh la kho lech (check_db bat); bao nguyen
        out["trang_thai"], out["ly_do"] = "khong_noi_duoc", "nhan vat tu khong co canh po_xuat_nhan_vt trong kho"
        return out
    po_ids = _uniq(x["id"] for x in po["nut"])
    info, out["line"], out["model"] = _po(factory, po_ids, tran, run, v)
    for x in po["nut"]:
        x.update({k: info.get(x["id"], {}).get(k) for k in ("code", "name", "state")})
    rows = run(sql_nhan_sp_cua_po(v), [factory, po_ids, tran + 1])
    out["nhan_sp"] = _buoc([{"po_id": _int(r[0]), "id": _int(r[1]), "code": _txt(r[2]), "state": _txt(r[3]),
                             "ngay_nhan": _date(r[4])} for r in rows], tran, REL_SP_PO, _tt(REL_SP_PO))
    if not out["nhan_sp"]["nut"]:
        out["ghi_chu"].append("PO chua co nhan SP nao noi duoc trong kho")
    return out
