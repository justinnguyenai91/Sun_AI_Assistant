# -*- coding: utf-8 -*-
"""B10b-3a — LAN NGHI PHAM tu mot cum loi tren graph kg_edge (danh muc) + kg_tt_edge (thuc the), chi doc.

Nut dau: PO (po_ids), nhan SP (label_nos -> PO qua nhan_sp_thuoc_po) va / hoac CUM LOI = PO co loi thanh pham MANUAL
tren mot line trong khoang ngay (tuy chon mot hien tuong) — dung luat "loi cua lenh" cua core_35 / B04c. Tu tap PO do
lan `buoc` buoc theo danh sach trang DI_TIEP (loai nguon, rel, chieu); moi buoc MOT cau SQL.

Vi sao danh sach trang chu khong "moi canh": line / model / nha may la nut hang chuc nghin PO (hub) — di qua chung thi
moi PO cua nha may deu thanh nghi pham. Chung la THUOC TINH cua cum (dem so PO noi toi), khong bao gio vao bien.
Ca (kg_edge.shift) cung chi dem, khong co nut ca.

Chan dong: nut nao co hon `nhanh` canh moi trong mot buoc (vat tu dung chung: oc, keo...) KHONG duoc mo — mo mot phan
(top `nhanh` theo n_rows) la chon nghi pham theo thu tu sap xep, khong theo du lieu. Ghi ten nut vao bi_cat.
Khong chac (hub, het tran, nut khong co trong kg_node) -> khong di tiep, ghi bi_cat.

Thuan nhu truy_vet: nhan `run(sql, params)` cua nguoi goi, tham so $1..$n; moi so trong ket qua deu tu SQL.
KHONG loc ngay tren canh: ngay nhan kg_tt (+7 gio) lech kg_edge (B10b-1a2) -> chi loc ngay o cau cum loi (fact_defect).

Chua noi chat (B10b-3b do tren du lieu that truoc). Do 10/10 tren fixture (hub 70.000 canh): cau buoc co hub ~1 s
voi jit = off, ~2,3 s voi JIT mac dinh (bien dich ~1,3 s) — nguoi goi nen chay tren phien jit = off nhu KG_CHECK_PLAN.
"""
import datetime

from app.dw import build_core as bc
from app.dw import load_raw as lr
from app.dw import truy_vet as tv

V = bc.SUN_CORE_VIEW

BUOC_MAC_DINH, BUOC_MIN, BUOC_MAX = 3, 2, 4
NHANH_MAC_DINH, NHANH_MAX = 50, 200
TRAN_MAC_DINH, TRAN_MAX = tv.TRAN_MAC_DINH, tv.TRAN_TOI_DA
BIGINT_MAX = 2 ** 63 - 1

DM, TT = "dm", "tt"
_BANG = {DM: bc.KG_EDGE_TABLE, TT: bc.KG_TT_EDGE_TABLE}
REL_SP_PO, REL_PO_VT, REL_VT_LA = (r[1] for r in bc.KG_TT_RELS)

# (bang, nguon, rel, dich, chieu) — (nguon, rel, dich) dung chieu luu trong kho (test doi chieu bc.KG_RELS /
# bc.KG_TT_RELS: sai ten thi SQL ra 0 dong im lang). 'xuoi' = di tu nguon sang dich, 'nguoc' = tu dich ve nguon.
# KHONG co: po_tren_line / po_lam_model / cay 'chua' (dich la thuoc tinh), nhan_sp_thuoc_po (PO hang nghin nhan SP,
# nhan SP khong phai nghi pham), may_dung / may_bao_tri (nguon la line — thuoc tinh, khong lam nut dau buoc sau).
# Ngoai le duy nhat cua 'chua' (H23 b): tram -> may, CHI xuoi — may gan tram PO loi da quet. Nguon la tram trong bien
# nen chi ra may cua tram PO da di qua; khong bao gio di tu line / process (ca line -> moi may thanh nghi pham),
# khong nguoc (may -> tram cung chi la tram cha, va may khong lam nguon). May la LA: khong co trong LOAI_BIEN (khong
# luat nao lay may lam nguon — them $k thua lam Postgres loi kieu tham so) nen vao `tham` nhung khong mo tiep.
# May DELETED van ra (lan khong loc ngay / trang thai tren canh, nhu moi canh khac).
DI_TIEP = (
    (DM, "po", "po_quet_tram", "work_station", "xuoi"),
    (DM, "po", "po_quet_tram", "work_station", "nguoc"),
    (DM, "po", "po_co_loi", "work_station", "xuoi"),
    (DM, "po", "po_co_loi", "work_station", "nguoc"),
    (DM, "po", "po_co_loi", "process", "xuoi"),
    (DM, "po", "po_co_loi", "process", "nguoc"),
    (DM, "work_station", "loi_hien_tuong", "symptom", "xuoi"),
    (DM, "work_station", "loi_hien_tuong", "symptom", "nguoc"),
    (DM, "po", "po_nhan_vat_tu", "material", "xuoi"),
    (DM, "po", "po_nhan_vat_tu", "material", "nguoc"),
    (DM, "partner", "ncc_giao_vat_tu", "material", "xuoi"),
    (DM, "partner", "ncc_giao_vat_tu", "material", "nguoc"),
    (DM, "material", "bom_con", "material", "xuoi"),
    (DM, "material", "bom_con", "material", "nguoc"),
    (TT, "po", REL_PO_VT, "nhan_vt", "xuoi"),
    (TT, "po", REL_PO_VT, "nhan_vt", "nguoc"),
    (TT, "nhan_vt", REL_VT_LA, "material", "xuoi"),
    (TT, "nhan_vt", REL_VT_LA, "material", "nguoc"),
    (DM, "work_station", bc.KG_TREE_REL, "equipment", "xuoi"),
)
# Loai nut co the nam o bien (moi loai mot tham so bigint[] co dinh vi tri — $2.. theo thu tu nay)
LOAI_BIEN = ("po", "work_station", "process", "symptom", "material", "partner", "nhan_vt")
# Thuoc tinh cua cum: loai nut + rel (po_lam_model tro sang material nhung la MODEL — khong phai vat tu nghi pham)
THUOC_TINH_LOAI = ("factory", "plant", "team", "group", "part", "line")
THUOC_TINH_REL = (("po", "po_tren_line", "line"), ("po", "po_co_loi", "line"), ("po", "po_lam_model", "material"))
# Rel co ca (muc ngay, kg_edge.shift) dem PO theo ca
REL_CA = ("po_quet_tram", "po_co_loi")
# (rel, loai dich) KHONG dem vao hub va khong bi cat boi hub (H25 c, chu SP 11/10): luat hub chi chan tram lan sang PO
# khac; tram dong (khac laser hang nghin PO) van phai ra may cua no, chi chiu tran tong. May / tram it (1 tram = 1 may)
# nen SQL khong gioi han so canh nay theo nhanh. None = khong ngoai le (dot bien trong test).
MAY_NGOAI_HUB = (bc.KG_TREE_REL, "equipment")
# Tram -> may chi khi tram toi tu PO qua mot rel nay (PO da quet / ghi loi o tram). Tram toi qua hien tuong (tram khac
# cung loi) thi khong chac PO nao da di qua -> khong ra may cua no (khong chac thi khong lam).
REL_TRAM_QUET = ("po_quet_tram", "po_co_loi")

# Do chac cua canh: kg_tt lay tu build_core; kg_edge: cot cua chinh PO / tram ghi -> thang; xuat kho cho PO = DA XUAT
# cho PO (nhu po_xuat_nhan_vt) -> qua_po; NCC theo vat tu (truy_vet); BOM la dinh muc, khong phai cai da lap.
# chua (tram -> may): may ghi thang tram cha trong danh muc -> thang (may cua tram, khong noi may da lam PO nao).
DO_CHAC = dict(bc.KG_TT_REL_DO_CHAC, po_quet_tram="thang", po_co_loi="thang", loi_hien_tuong="thang",
               po_nhan_vat_tu="qua_po", chua="thang", ncc_giao_vat_tu=tv.DO_CHAC_DM[tv.REL_NCC], bom_con="dinh_muc")
GHI_CHU_DO_CHAC = {"qua_po": tv.GHI_CHU_QUA_PO, "theo_vat_tu": tv.GHI_CHU_NCC,
                   "dinh_muc": "BOM la dinh muc (vat tu con theo thiet ke), khong phai lo / nhan da lap vao hang"}


class LanError(ValueError):
    pass


# ----------------------------------------------------------------------------- kiem dau vao
def _so_nguyen(x, ten, lo, hi):
    # bool la con cua int; str so ("5") khong tu doi — nguoi goi phai dua dung kieu
    if isinstance(x, bool) or not isinstance(x, int) or not lo <= x <= hi:
        raise LanError("%s phai la so nguyen %d..%d: %r" % (ten, lo, hi, x))
    return x


def _ds_id(xs, ten, tran):
    if xs is None:
        return []
    if not isinstance(xs, (list, tuple)):
        raise LanError("%s phai la danh sach: %r" % (ten, xs))
    out = sorted({_so_nguyen(x, ten, 1, BIGINT_MAX) for x in xs})
    if len(out) > tran:
        raise LanError("%s co %d id, tran %d" % (ten, len(out), tran))
    return out


def _ds_ma(xs, tran):
    if xs is None:
        return []
    if not isinstance(xs, (list, tuple)):
        raise LanError("label_nos phai la danh sach: %r" % (xs,))
    out = []
    for x in xs:
        try:
            tv._kiem_ma(x, "label_no")
        except tv.TruyVetError as e:
            raise LanError(str(e)) from None
        if x not in out:
            out.append(x)
    if len(out) > tran:
        raise LanError("label_nos co %d ma, tran %d" % (len(out), tran))
    return out


def _ngay(x, ten):
    # datetime la con cua date: gio trong khoang ngay la mo ho -> loai
    if type(x) is not datetime.date:
        raise LanError("%s phai la datetime.date: %r" % (ten, x))
    return x


def _cum(c):
    if c is None:
        return None
    if not isinstance(c, dict) or set(c) - {"line_id", "date_from", "date_to", "symptom_id"}:
        raise LanError("cum phai la dict line_id / date_from / date_to / symptom_id: %r" % (c,))
    out = {"line_id": _so_nguyen(c.get("line_id"), "cum.line_id", 1, BIGINT_MAX),
           "date_from": _ngay(c.get("date_from"), "cum.date_from"), "date_to": _ngay(c.get("date_to"), "cum.date_to"),
           "symptom_id": None}
    if out["date_from"] > out["date_to"]:
        raise LanError("cum.date_from %s sau date_to %s" % (out["date_from"], out["date_to"]))
    if c.get("symptom_id") is not None:
        out["symptom_id"] = _so_nguyen(c["symptom_id"], "cum.symptom_id", 1, BIGINT_MAX)
    return out


def kiem(factory, po_ids=None, label_nos=None, cum=None, buoc=BUOC_MAC_DINH, nhanh=NHANH_MAC_DINH,
         tran=TRAN_MAC_DINH):
    """Moi loi dau vao ra LanError TRUOC khi chay SQL nao."""
    if not isinstance(factory, str) or factory not in lr.LIVE.values():
        raise LanError("ma nha may la: %r (hop le: %s)" % (factory, ", ".join(sorted(lr.LIVE.values()))))
    buoc = _so_nguyen(buoc, "buoc", BUOC_MIN, BUOC_MAX)
    nhanh = _so_nguyen(nhanh, "nhanh", 1, NHANH_MAX)
    tran = _so_nguyen(tran, "tran", 1, TRAN_MAX)
    po_ids, label_nos, cum = _ds_id(po_ids, "po_ids", tran), _ds_ma(label_nos, tran), _cum(cum)
    if not po_ids and not label_nos and cum is None:
        raise LanError("can it nhat mot nut dau: po_ids / label_nos / cum")
    return factory, po_ids, label_nos, cum, buoc, nhanh, tran


# ----------------------------------------------------------------------------- SQL
def sql_po_cum_loi(v=V):
    """$1 factory, $2 line_id, $3 date_from, $4 date_to, $5 symptom_id (NULL = moi hien tuong), $6 tran+1 ->
    (po_id, so_loi). Luat core_35: level 'product', MANUAL, PO cung nha may (po_factory_code = $1)."""
    return ("SELECT f.po_id, sum(f.qty) FROM {v}.fact_defect f WHERE f.factory = $1::text AND f.level = 'product' "
            "AND f.input_type = 'MANUAL' AND f.po_factory_code = $1::text AND f.po_id IS NOT NULL "
            "AND f.line_id = $2::bigint AND f.date BETWEEN $3::date AND $4::date "
            "AND ($5::bigint IS NULL OR f.symptom_id = $5::bigint) GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT $6::int"
            ).format(v=v)


def sql_po_cua_nhan(v=V):
    """$1 factory, $2 text[] ma nhan SP, $3 tran+1 -> (ma, po_id)."""
    return ("SELECT DISTINCT n.code, e.dst_id FROM {v}.{tn} n JOIN {v}.{te} e ON e.factory = $1::text "
            "AND e.src_type = 'nhan_sp' AND e.rel = '{r}' AND e.dst_type = 'po' AND e.src_id = n.node_id "
            "WHERE n.factory = $1::text AND n.node_type = 'nhan_sp' AND n.code = ANY($2::text[]) "
            "ORDER BY 1, 2 LIMIT $3::int").format(v=v, tn=bc.KG_TT_NODE_TABLE, te=bc.KG_TT_EDGE_TABLE, r=REL_SP_PO)


def _nhanh_sql(v, bang, chieu, canh, loai_bien):
    # Mot nhanh = mot lan quet (bang, chieu), khong phai mot lan / rel: 18 lan quet kg_edge moi buoc lam ke hoach
    # vuot nguong JIT cua Postgres (do 10/10 tren fixture: ~2 s chi de bien dich). Nut bien di vao qua $k cua dung
    # loai — id khong bao gio noi vao chuoi.
    tu, toi = ("src", "dst") if chieu == "xuoi" else ("dst", "src")
    theo = {}
    for s, rel, d in canh:
        nt, ot = (s, d) if chieu == "xuoi" else (d, s)
        theo.setdefault(nt, []).append("('%s', '%s', '%s')" % (s, rel, d))
    dk = " OR ".join("(e.{tu}_type = '{nt}' AND e.{tu}_id = ANY(${k}::bigint[]) AND (e.src_type, e.rel, e.dst_type) "
                     "IN ({ds}))".format(tu=tu, nt=nt, k=2 + loai_bien.index(nt), ds=", ".join(ds))
                     for nt, ds in theo.items())
    return ("SELECT e.{tu}_type AS nt, e.{tu}_id AS ni, e.rel, '{ch}'::text AS ch, e.{toi}_type AS ot, "
            "e.{toi}_id AS oi, e.n_rows AS n FROM {v}.{b} e WHERE e.factory = $1::text AND ({dk})").format(
        tu=tu, toi=toi, ch=chieu, v=v, b=_BANG[bang], dk=dk)


def _nhom(di_tiep):
    nhom = {}
    for bang, s, rel, d, chieu in di_tiep:
        nhom.setdefault((bang, chieu), []).append((s, rel, d))
    return nhom


def sql_buoc(v=V, di_tiep=None, loai_bien=None):
    """$1 factory, $2..$(L+1) bigint[] bien theo LOAI_BIEN, $(L+2) text[] + $(L+3) bigint[] nut da tham, $(L+4) nhanh+1
    -> (loai_nguon, id_nguon, rel, chieu, loai, id, n_rows, hang, ma). Moi nguon toi da nhanh+1 canh MOI (hang theo
    n_rows giam dan, roi rel / chieu / loai / id — xac dinh): co dong hang nhanh+1 la biet nguon la hub."""
    di_tiep = DI_TIEP if di_tiep is None else di_tiep
    loai_bien = LOAI_BIEN if loai_bien is None else loai_bien
    L = len(loai_bien)
    parts = " UNION ALL ".join(_nhanh_sql(v, b, ch, canh, loai_bien) for (b, ch), canh in _nhom(di_tiep).items())
    # Canh may dem hang rieng (khong lam tram thanh hub) va khong bi cat theo hang — xem MAY_NGOAI_HUB
    may = ("(g.rel = '%s' AND g.ot = '%s')" % MAY_NGOAI_HUB) if MAY_NGOAI_HUB else "false"
    return (
        "WITH c AS ({p}), "
        "g AS (SELECT c.nt, c.ni, c.rel, c.ch, c.ot, c.oi, sum(c.n) AS n FROM c WHERE NOT EXISTS (SELECT 1 FROM "
        "unnest(${a}::text[], ${b}::bigint[]) d(t, i) WHERE d.t = c.ot AND d.i = c.oi) GROUP BY 1, 2, 3, 4, 5, 6), "
        "r AS (SELECT g.*, {may} AS la_may, row_number() OVER (PARTITION BY g.nt, g.ni, {may} ORDER BY g.n DESC "
        "NULLS LAST, g.rel, g.ch, g.ot, g.oi) AS rn FROM g) "
        "SELECT r.nt, r.ni, r.rel, r.ch, r.ot, r.oi, r.n, r.rn, coalesce(x.code, y.code) FROM r "
        "LEFT JOIN LATERAL (SELECT k.code FROM {v}.{dn} k WHERE k.factory = $1::text AND r.ot <> 'nhan_vt' "
        "AND k.node_type = r.ot AND k.node_id = r.oi ORDER BY k.code LIMIT 1) x ON true "
        "LEFT JOIN LATERAL (SELECT t.code FROM {v}.{tn} t WHERE t.factory = $1::text AND r.ot = 'nhan_vt' "
        "AND t.node_type = r.ot AND t.node_id = r.oi ORDER BY t.code LIMIT 1) y ON true "
        "WHERE r.rn <= ${k}::int OR r.la_may ORDER BY 1, 2, 8, 3, 4, 5, 6").format(
        p=parts, a=L + 2, b=L + 3, k=L + 4, v=v, dn=bc.KG_NODE_TABLE, tn=bc.KG_TT_NODE_TABLE, may=may)


def sql_thuoc_tinh(v=V):
    """$1 factory, $2 bigint[] PO cua cum (nut dau), $3 bigint[] moi PO da tham -> (loai, id, ma, rel, so_po_cum,
    so_po_lan). Line / model / nha may / ca — dem PO, khong phai nut."""
    tt = " OR ".join("(e.rel = '%s' AND e.dst_type = '%s')" % (r, d) for _s, r, d in THUOC_TINH_REL)
    ca = ", ".join("'%s'" % r for r in REL_CA)
    return (
        "SELECT x.loai, x.id, coalesce(k.code, x.ma), x.rel, x.cum, x.lan FROM ("
        "SELECT e.dst_type AS loai, e.dst_id AS id, NULL::text AS ma, e.rel, "
        "count(DISTINCT e.src_id) FILTER (WHERE e.src_id = ANY($2::bigint[])) AS cum, count(DISTINCT e.src_id) AS lan "
        "FROM {v}.{te} e WHERE e.factory = $1::text AND e.src_type = 'po' AND ({tt}) "
        "AND e.src_id = ANY($3::bigint[]) GROUP BY 1, 2, 4 "
        "UNION ALL SELECT 'ca', NULL, e.shift, NULL, "
        "count(DISTINCT e.src_id) FILTER (WHERE e.src_id = ANY($2::bigint[])), count(DISTINCT e.src_id) "
        "FROM {v}.{te} e WHERE e.factory = $1::text AND e.src_type = 'po' AND e.rel IN ({ca}) AND e.shift IS NOT NULL "
        "AND e.src_id = ANY($3::bigint[]) GROUP BY 3 "
        "UNION ALL SELECT 'factory', NULL, $1::text, NULL, "
        "count(DISTINCT p.node_id) FILTER (WHERE p.node_id = ANY($2::bigint[])), count(DISTINCT p.node_id) "
        "FROM {v}.{tn} p WHERE p.factory = $1::text AND p.node_type = 'po' AND p.node_id = ANY($3::bigint[])"
        ") x LEFT JOIN LATERAL (SELECT k.code FROM {v}.{tn} k WHERE k.factory = $1::text AND x.id IS NOT NULL "
        "AND k.node_type = x.loai AND k.node_id = x.id ORDER BY k.code LIMIT 1) k ON true "
        "ORDER BY 1, 5 DESC, 6 DESC, 3, 2, 4").format(v=v, te=bc.KG_EDGE_TABLE, tn=bc.KG_NODE_TABLE, tt=tt, ca=ca)


# ----------------------------------------------------------------------------- doc gia tri
_txt, _int = tv._txt, tv._int


def _tach(rows, nhanh):
    """rows cua mot buoc (sap theo nguon, hang) -> (giu, hub). Nguon co hon `nhanh` canh moi -> hub, bo HET canh cua
    no (khong mo mot phan) — tru canh may (MAY_NGOAI_HUB): khong dem, va tram la hub van giu may (H25 c)."""
    theo, may = {}, []
    for r in rows:
        if MAY_NGOAI_HUB and (r["rel"], r["loai"]) == MAY_NGOAI_HUB:
            may.append(r)
        else:
            theo.setdefault((r["tu_loai"], r["tu_id"]), []).append(r)
    giu, hub = [], []
    for k, rs in theo.items():
        if len(rs) > nhanh:
            hub.append((k, len(rs)))
        else:
            giu.extend(rs)
    # Giu thu tu cua SQL (nguon, hang, rel...) de cat tran xac dinh
    vi_tri = {id(r): j for j, r in enumerate(rows)}
    giu.extend(may)
    giu.sort(key=lambda r: vi_tri[id(r)])
    return giu, hub


# ----------------------------------------------------------------------------- lan
def _nut_dau(factory, po_ids, label_nos, cum, tran, run, v, out):
    nguon = {}  # po_id -> [nguon]
    for p in po_ids:
        nguon.setdefault(p, []).append("po_ids")
    if label_nos:
        rows = run(sql_po_cua_nhan(v), [factory, label_nos, tran + 1])
        if len(rows) > tran:
            out["bi_cat"].append({"buoc": 0, "ly_do": "nhan_vuot_tran", "tran": tran})
            rows = rows[:tran]
        co = set()
        for r in rows:
            co.add(_txt(r[0]))
            nguon.setdefault(_int(r[1]), []).append("nhan:" + _txt(r[0]))
        # Nhan chi o nha may kia / khong co / khong noi PO: cung mot ly do, khong nhac nha may kia
        out["nut_dau"]["nhan_khong_noi"] = [m for m in label_nos if m not in co]
    if cum is not None:
        rows = run(sql_po_cum_loi(v), [factory, cum["line_id"], cum["date_from"], cum["date_to"], cum["symptom_id"],
                                       tran + 1])
        out["nut_dau"]["cum"] = dict(cum, so_po=min(len(rows), tran), bi_cat=len(rows) > tran)
        if len(rows) > tran:
            out["bi_cat"].append({"buoc": 0, "ly_do": "cum_vuot_tran", "tran": tran})
            rows = rows[:tran]
        for r in rows:
            nguon.setdefault(_int(r[0]), []).append("cum")
        out["nut_dau"]["cum"]["so_loi"] = {_int(r[0]): tv._txt(r[1]) for r in rows}
    ids = sorted(nguon)
    if len(ids) > tran:
        out["bi_cat"].append({"buoc": 0, "ly_do": "nut_dau_vuot_tran", "tran": tran, "bo": len(ids) - tran})
        ids = ids[:tran]
    info = {_int(r[0]): _txt(r[1]) for r in run(tv.sql_po_info(v), [factory, ids])} if ids else {}
    po = [{"loai": "po", "id": i, "ma": info.get(i), "nguon": nguon[i]} for i in ids if info.get(i) is not None]
    # PO khong co trong kg_node cua nha may nay (khong co / nha may kia / DELETED): khong lan tu do
    out["nut_dau"]["khong_co_po"] = [i for i in ids if info.get(i) is None]
    out["nut_dau"]["po"] = po
    return po


def lan(factory, run, po_ids=None, label_nos=None, cum=None, buoc=BUOC_MAC_DINH, nhanh=NHANH_MAC_DINH,
        tran=TRAN_MAC_DINH, v=V):
    """Lan `buoc` buoc tu nut dau. Ket qua {nut_dau, buoc: [{buoc, nut, bi_cat}], thuoc_tinh, bi_cat, ...}.
    `tran` = tong so nut (ke ca nut dau), `nhanh` = so canh moi toi da cua MOT nut trong MOT buoc."""
    factory, po_ids, label_nos, cum, buoc, nhanh, tran = kiem(factory, po_ids, label_nos, cum, buoc, nhanh, tran)
    out = {"factory": factory, "tham_so": {"buoc": buoc, "nhanh": nhanh, "tran": tran}, "trang_thai": "ok",
           "nut_dau": {}, "buoc": [], "thuoc_tinh": [], "bi_cat": [], "ghi_chu_do_chac": {}}
    po = _nut_dau(factory, po_ids, label_nos, cum, tran, run, v, out)
    if not po:
        out["trang_thai"] = "khong_co_nut_dau"
        return out
    tham = {("po", x["id"]) for x in po}
    ma = {("po", x["id"]): x["ma"] for x in po}
    bien = sorted(tham)
    tram_quet = set()
    for b in range(1, buoc + 1):
        cat = []
        step = {"buoc": b, "nut": [], "bi_cat": cat}
        out["buoc"].append(step)
        if not bien:
            break
        if len(tham) >= tran:
            cat.append({"buoc": b, "ly_do": "het_tran", "tran": tran, "bien_khong_mo": len(bien)})
            break
        vt = sorted(tham)
        params = [factory] + [[i for t, i in bien if t == loai] for loai in LOAI_BIEN] + [
            [t for t, _ in vt], [i for _, i in vt], nhanh + 1]
        rows = [{"tu_loai": _txt(r[0]), "tu_id": _int(r[1]), "rel": _txt(r[2]), "chieu": _txt(r[3]),
                 "loai": _txt(r[4]), "id": _int(r[5]), "n_rows": _int(r[6]), "ma": _txt(r[8])}
                for r in run(sql_buoc(v), params)]
        giu, hub = _tach(rows, nhanh)
        for (t, i), so in hub:
            cat.append({"buoc": b, "ly_do": "hub", "loai": t, "id": i, "ma": ma.get((t, i)),
                        "so_canh_moi_toi_thieu": so, "nhanh": nhanh})
        moi, bo_may = [], set()
        for r in giu:
            k = (r["loai"], r["id"])
            if r["rel"] == bc.KG_TREE_REL and (r["tu_loai"], r["tu_id"]) not in tram_quet:
                bo_may.add(r["tu_id"])
                continue
            if k in tham or any(k == (x["loai"], x["id"]) for x in moi):
                continue
            moi.append({"loai": r["loai"], "id": r["id"], "ma": r["ma"], "tu": (r["tu_loai"], r["tu_id"]),
                        "rel": r["rel"], "chieu": r["chieu"], "do_chac": DO_CHAC[r["rel"]], "n_rows": r["n_rows"]})
        if bo_may:
            cat.append({"buoc": b, "ly_do": "tram_khong_quet", "loai": "work_station", "ids": sorted(bo_may)})
        # Tram toi tu PO o buoc nay (ca khi tram da co trong moi qua canh khac) -> buoc sau duoc ra may cua no
        tram_quet |= {(r["loai"], r["id"]) for r in giu if r["tu_loai"] == "po" and r["rel"] in REL_TRAM_QUET
                      and r["loai"] == "work_station"}
        con = tran - len(tham)
        if len(moi) > con:
            cat.append({"buoc": b, "ly_do": "tran", "tran": tran, "bo": len(moi) - con})
            moi = moi[:con]
        step["nut"] = moi
        bien = []
        for x in moi:
            k = (x["loai"], x["id"])
            tham.add(k)
            ma[k] = x["ma"]
            if x["do_chac"] in GHI_CHU_DO_CHAC:
                out["ghi_chu_do_chac"][x["do_chac"]] = GHI_CHU_DO_CHAC[x["do_chac"]]
            if x["ma"] is None:
                # Canh tro toi nut khong co trong kg_node / kg_tt_node: kho lech -> khong chac, khong mo
                cat.append({"buoc": b, "ly_do": "khong_co_nut", "loai": x["loai"], "id": x["id"]})
            else:
                bien.append(k)
        bien.sort()
    for s in out["buoc"]:
        out["bi_cat"].extend(s["bi_cat"])
    cum_po = [x["id"] for x in po]
    moi_po = sorted(i for t, i in tham if t == "po")
    out["thuoc_tinh"] = [{"loai": _txt(r[0]), "id": _int(r[1]), "ma": _txt(r[2]), "rel": _txt(r[3]),
                          "so_po_cum": _int(r[4]), "so_po_lan": _int(r[5])}
                         for r in run(sql_thuoc_tinh(v), [factory, cum_po, moi_po])]
    out["so_nut"] = len(tham)
    return out
