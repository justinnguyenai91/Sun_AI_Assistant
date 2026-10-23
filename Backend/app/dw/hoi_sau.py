# -*- coding: utf-8 -*-
"""B11a — HOI SAU: (nha may, chi so loi / dung, line, model, khoang ngay) -> danh sach nghi pham xep hang kem bang chung.

Chuoi (ROADMAP 7.3b): graph lan rong -> nghi pham -> cham diem thong ke -> xep hang kem bang chung. O day:
  * Nghi pham lay tu DU LIEU (facts_daily_*), khong tu graph: graph chi noi "nut nay noi toi line / model qua canh
    nao" (bang chung). Lay nghi pham tu graph thi nut bi cat boi LIMIT / stop_types se mat khoi bang xep hang ma khong
    ai thay.
  * Cham diem: ty le ky xet so voi NEN = NEN_NGAY ngay lien truoc date_from, cung line (x model khi co). Chi cong TU va
    MAU roi moi chia (luat core_98: ty le khong cong duoc qua ngay / line).
  * Nhom 'lich_nhan_luc' LUON co (B40x: lich lam viec N10 / nguoi truc N11 khong thanh canh graph, doc thang
    fact_work_calendar / fact_line_workforce khi cham diem). Do phu nguoi truc thap van in, khong bo.

Thuan: khong tu mo ket noi. phan_tich() nhan `run(sql, params)` cua nguoi goi (tham so $1..$n, tra danh sach dong,
moi dong la tuple / list cot theo thu tu SELECT; gia tri la so / chuoi / date / None — chuoi rong coi la NULL nhu psql
-A). Moi so in ra deu tu SQL, LLM chi dien giai.
"""
import datetime
import math
import time
import unicodedata
from decimal import Decimal, InvalidOperation

from app.dw import build_core as bc
from app.dw import build_sun_core as bsc
from app.dw import load_raw as lr

V = bc.SUN_CORE_VIEW  # schema view gop hai nha may trong sun_core

CHI_SO = ("loi", "dung")
NEN_NGAY = 28
# Du mau: CA HAI cua so (ky xet va nen) phai co >= MIN_SP san pham VA >= MIN_NGAY ngay co san xuat. Thieu thi van in so
# nhung xep duoi moi nghi pham du mau — ty le tren 29 sp / 4 ngay de nhay vi mot hai con loi.
MIN_SP = 30
MIN_NGAY = 5
# Khoang ngay toi da cua ky xet: lich_nhan_luc sinh mot dong / ngay (ca nen), nam la du cho "thang nay vs thang truoc"
KY_TOI_DA_NGAY = 366
NGHI_PHAM_TOI_DA = 20
# Walk (B40e): nut dau luon lan; line / material / cay to chuc la nut trung tam (ROADMAP 7.3b: thuoc tinh cham diem,
# khong phai duong di tiep) -> van co trong ket qua nhung khong lan. 3 buoc: line -> process -> work_station -> symptom.
WALK_BUOC = 3
STOP_TYPES_MAC_DINH = ("factory", "plant", "team", "group", "line", "material")
WALK_NUT_TOI_DA = 5000
MODEL_NUT_TOI_DA = 3  # ma model trung nhieu id vat tu (ma trung giua id) -> walk toi da tung nay nut
CANH_MOI_NGHI_PHAM = 3
# Ma model chi di qua $n (khong bao gio noi vao SQL) -> chi chan do dai, ky tu dieu khien (Cc) va surrogate le (Cs:
# khong ma hoa UTF-8 duoc -> driver bao loi giua chung thay vi HoiSauError truoc SQL). Ma that co ky tu la
# (sun_core FAC01 ' T66484C' co NBSP dau, 888 sp): giu nguyen, khong strip / chuan hoa — chuan hoa la viec cua kho.
MODEL_DAI_TOI_DA = 100
LINE_NUT_TOI_DA = 20  # line_code trung nhieu id -> chi can du de liet ke, khong doan
# Walk bi cat: giu nut loai nghi pham truoc (dung thu tu nay), roi loai khac, roi theo ma nut. Cat theo ma thuan thi
# nut line / material (chu cai dau nho) chiem cho, nut symptom nam cuoi bang chu cai bi cat dau tien.
LOAI_UU_TIEN = ("symptom", "work_station", "equipment", "material")

# loai nghi pham -> loai nut graph (ma trong facts_daily_* = code cua kg_node cung loai)
NUT_CUA_LOAI = {"symptom": "symptom", "part_material": "material", "equipment": "equipment",
                "work_station": "work_station"}

NGUON = {
    "symptom": "%s.facts_daily_defect (level='product', input_type='MANUAL', khoa line_id x model_code x symptom_code)" % V,
    "part_material": "%s.facts_daily_defect (level='part', moi input_type — part khong ghi, khoa line_id x model_code x "
                     "part_material_code; qty = so vat tu met/kg, KHONG cong voi loi san pham)" % V,
    "equipment": "%s.facts_daily_loss (scope='production', is_valid, productivity='Y', khoa line_id x equipment_code)" % V,
    "work_station": "%s.facts_daily_loss (scope='production', is_valid, productivity='Y', khoa line_id x "
                    "workstation_code)" % V,
}
MAU_NGUON = {
    "loi": "%s.facts_daily_output.qty (khoa line_id x model_code)" % V,
    "dung": "%s.facts_daily_line_oee.work_minutes (khoa line_id x date; lich process cuoi)" % V,
}
GHI_CHU_LINE = {
    "loi": "facts_daily_defect.line_id = chuyen cua TRAM ghi loi (B38c); facts_daily_output.line_id = chuyen cua luot "
           "quet -> tu va mau co the lech chuyen khi tram ghi loi thuoc chuyen khac.",
    "dung": "facts_daily_loss / facts_daily_line_oee khong co model: chi so dung xet ca line, model (neu co) chi dung "
            "cho walk.",
}


class HoiSauError(ValueError):
    pass


# ----------------------------------------------------------------------------- kiem dau vao
def _ngay(v, ten):
    # Chi datetime.date dung kieu: datetime mang gio (cat ve ngay la doan), lop con co the ghi de isoformat
    if type(v) is not datetime.date:
        raise HoiSauError("%s phai la datetime.date: %r" % (ten, v))
    return v


def kiem(factory, chi_so, line_id, model_code, date_from, date_to):
    if not isinstance(factory, str) or factory not in lr.LIVE.values():
        raise HoiSauError("ma nha may la: %r (hop le: %s)" % (factory, ", ".join(sorted(lr.LIVE.values()))))
    if not isinstance(chi_so, str) or chi_so not in CHI_SO:
        raise HoiSauError("chi_so phai la %s: %r" % ("/".join(CHI_SO), chi_so))
    # bool la con cua int; id di vao walk_sql (so nguyen bigint) va $n ::bigint
    if isinstance(line_id, bool) or not isinstance(line_id, int) or not bsc.BIGINT_MIN <= line_id <= bsc.BIGINT_MAX:
        raise HoiSauError("line_id phai la so nguyen bigint: %r" % (line_id,))
    if model_code is not None and (
            not isinstance(model_code, str) or not 1 <= len(model_code) <= MODEL_DAI_TOI_DA
            or any(unicodedata.category(c) in ("Cc", "Cs") for c in model_code)):
        raise HoiSauError("model_code la: %r" % (model_code,))
    # Thieu ngay -> loi, khong mac dinh "hom nay" (CLAUDE.md quy tac 6: hoi lai khi thieu moc thoi gian)
    if date_from is None or date_to is None:
        raise HoiSauError("thieu khoang ngay: date_from=%r date_to=%r" % (date_from, date_to))
    d0, d1 = _ngay(date_from, "date_from"), _ngay(date_to, "date_to")
    if d0 > d1:
        raise HoiSauError("date_from %s sau date_to %s" % (d0, d1))
    if (d1 - d0).days + 1 > KY_TOI_DA_NGAY:
        raise HoiSauError("ky xet %d ngay, toi da %d" % ((d1 - d0).days + 1, KY_TOI_DA_NGAY))
    nen_tu(d0)  # sat date.min -> nen tran; bao o day de khong lot OverflowError khi da goi run
    return d0, d1


def nen_tu(date_from):
    """Ngay dau cua nen: NEN_NGAY ngay lien truoc date_from (nen = [nen_tu, date_from - 1])."""
    try:
        return date_from - datetime.timedelta(days=NEN_NGAY)
    except OverflowError:
        raise HoiSauError("date_from %s qua sat date.min: nen %d ngay truoc tran" % (date_from, NEN_NGAY))


# ----------------------------------------------------------------------------- doc gia tri
def _so(v):
    """So tu SQL -> float hoac None. NULL / '' / NaN / vo cung = None (khong de NaN lot vao phep chia / sap xep)."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, str):
        if v.strip() == "":
            return None
        try:
            v = Decimal(v.strip())
        except InvalidOperation:
            return None
    try:
        f = float(v)
    except (TypeError, ValueError, InvalidOperation):
        return None
    return f if math.isfinite(f) else None


def _bool(v):
    if isinstance(v, str):
        return v.strip().lower() in ("t", "true", "1")
    return bool(v)


def _txt(v):
    if v is None:
        return None
    s = str(v)
    return None if s == "" else s


def _date(v):
    if v is None or v == "":
        return None
    if type(v) is datetime.date:
        return v
    if isinstance(v, datetime.datetime):
        return v.date()
    return datetime.date.fromisoformat(str(v)[:10])


def ty_le(tu, mau):
    """tu / mau; mau 0 / NULL / NaN / am -> None (khong chia 0). tu NULL coi la 0: khong co dong = 0 su kien that."""
    m = _so(mau)
    if m is None or m <= 0:
        return None
    t = _so(tu)
    return (t if t is not None else 0.0) / m


def du_mau(sp, ngay):
    s, n = _so(sp), _so(ngay)
    return s is not None and n is not None and s >= MIN_SP and n >= MIN_NGAY


# ----------------------------------------------------------------------------- SQL
# Tham so chung cua sql_cham_diem / sql_lich: $1 factory, $2 line_id, $3 model_code|NULL, $4 date_from, $5 date_to,
# $6 nen_tu. Ky = date >= $4, nen = [$6, $4). Ca hai cua so mot lan quet.
_DK = ("{a}.factory = $1::text AND {a}.line_id = $2::bigint AND {a}.date >= $6::date AND {a}.date <= $5::date")


def sql_cham_diem(chi_so):
    """Dong ra: (kieu 'mau'|'tu', loai, ma, ky bool, so, dem, sp). 'mau': so = mau so, dem = so ngay co san xuat /
    lich, sp = san luong. 'tu': so = tu so cua (loai, ma), dem = so dong fact goc."""
    if chi_so == "loi":
        return (
            "WITH den AS (SELECT (o.date >= $4::date) AS ky, sum(o.qty) AS qty, "
            "count(DISTINCT o.date) FILTER (WHERE o.qty > 0) AS ngay FROM {v}.facts_daily_output o "
            "WHERE " + _DK.format(a="o") + " AND ($3::text IS NULL OR o.model_code = $3::text) GROUP BY 1), "
            "num AS (SELECT CASE d.level WHEN 'product' THEN 'symptom' ELSE 'part_material' END AS loai, "
            "CASE d.level WHEN 'product' THEN d.symptom_code ELSE d.part_material_code END AS ma, "
            "(d.date >= $4::date) AS ky, sum(d.qty) AS qty, sum(d.rows) AS rows FROM {v}.facts_daily_defect d "
            "WHERE " + _DK.format(a="d") + " AND ($3::text IS NULL OR d.model_code = $3::text) "
            # MANUAL chi cho product (luat B04c); dong part luon input_type NULL (sun_core 05/10: TMS 7.853 / DJVN
            # 6.984 dong facts part, 0 dong co input_type) -> loc MANUAL o part la bo sach loi linh kien
            "AND ((d.level = 'product' AND d.input_type = 'MANUAL') OR d.level = 'part') GROUP BY 1, 2, 3), "
            # Loc model thi dong part khong ghi model bi loai im lang -> dem rieng de in ghi chu, khong cong vao tu.
            # Dem = sum(rows) = dong goc MES (count(*) chi la so dong facts da gop ngay: sun_core 05/10 TMS line 3
            # model 10109-CA0 09/2026 count(*) 14 / 11 nhung sum(rows) 22 / 21)
            "bo AS (SELECT (d.date >= $4::date) AS ky, sum(d.qty) AS qty, sum(d.rows) AS rows "
            "FROM {v}.facts_daily_defect d WHERE " + _DK.format(a="d") + " AND $3::text IS NOT NULL "
            "AND d.level = 'part' AND (d.model_code IS NULL OR d.model_code = '') GROUP BY 1) "
            "SELECT 'mau', NULL::text, NULL::text, ky, qty, ngay, qty FROM den "
            "UNION ALL SELECT 'tu', loai, ma, ky, qty, rows, NULL FROM num "
            "UNION ALL SELECT 'bo', 'part_material', NULL::text, ky, qty, rows, NULL FROM bo").format(v=V)
    if chi_so == "dung":
        # $3 khong co trong bang dung nhung van khai bao kieu de mot bo tham so dung chung cho moi cau
        return (
            "WITH den AS (SELECT (o.date >= $4::date) AS ky, sum(o.work_minutes) AS phut, "
            "count(DISTINCT o.date) FILTER (WHERE o.work_minutes > 0) AS ngay, sum(o.out_qty) AS sp "
            "FROM {v}.facts_daily_line_oee o WHERE " + _DK.format(a="o") + " AND ($3::text IS NULL OR true) "
            "GROUP BY 1), "
            "l AS (SELECT * FROM {v}.facts_daily_loss l WHERE " + _DK.format(a="l") + " AND l.scope = 'production' "
            "AND l.is_valid IS TRUE AND l.productivity = 'Y'), "
            "num AS (SELECT 'equipment'::text AS loai, l.equipment_code AS ma, (l.date >= $4::date) AS ky, "
            "sum(l.minutes) AS phut, sum(l.rows) AS rows FROM l GROUP BY 1, 2, 3 "
            "UNION ALL SELECT 'work_station', l.workstation_code, (l.date >= $4::date), sum(l.minutes), sum(l.rows) "
            "FROM l GROUP BY 1, 2, 3) "
            "SELECT 'mau', NULL::text, NULL::text, ky, phut, ngay, sp FROM den "
            "UNION ALL SELECT 'tu', loai, ma, ky, phut, rows, NULL FROM num").format(v=V)
    raise HoiSauError("chi_so la: %r" % (chi_so,))


def sql_lich():
    """Mot dong / ngay cua [nen_tu, date_to]: (date, co_lich, phut_ke_hoach, ca, tang_ca, so_cong_doan, so_doan,
    nguoi_truc, ca_truc, san_luong).
    phut_ke_hoach = facts_daily_line_oee.work_minutes (lich PROCESS CUOI, luat chu SP 21/09: khong cong lich moi
    process); ca / tang ca / so doan tu fact_work_calendar (bo doan excluded). Tang ca = max theo process cua tong
    over_minutes hop le — cong qua process se nhan theo so cong doan."""
    return (
        "WITH d AS (SELECT g::date AS date FROM generate_series($6::date, $5::date, interval '1 day') g), "
        "c AS (SELECT * FROM {v}.fact_work_calendar c WHERE " + _DK.format(a="c") + " AND c.excluded IS NOT TRUE "
        "AND ($3::text IS NULL OR true) AND $4::date IS NOT NULL), "
        "cp AS (SELECT c.date, c.process_id, sum(c.over_minutes) FILTER (WHERE c.is_valid) AS ot, count(*) AS doan "
        "FROM c GROUP BY c.date, c.process_id), "
        "cal AS (SELECT cp.date, max(cp.ot) AS tang_ca, count(*) AS so_cd, sum(cp.doan) AS so_doan FROM cp "
        "GROUP BY cp.date), "
        "cs AS (SELECT c.date, string_agg(DISTINCT c.shift, ',' ORDER BY c.shift) AS ca FROM c GROUP BY c.date), "
        "oee AS (SELECT o.date, sum(o.work_minutes) AS phut, sum(o.out_qty) AS sp FROM {v}.facts_daily_line_oee o "
        "WHERE " + _DK.format(a="o") + " GROUP BY o.date), "
        "wf AS (SELECT w.date, sum(w.headcount) AS nguoi, string_agg(w.shifts, ',' ORDER BY w.shifts) AS ca_truc "
        "FROM {v}.fact_line_workforce w WHERE " + _DK.format(a="w") + " GROUP BY w.date) "
        "SELECT d.date, (cal.date IS NOT NULL), oee.phut, cs.ca, cal.tang_ca, cal.so_cd, cal.so_doan, wf.nguoi, "
        "wf.ca_truc, oee.sp FROM d LEFT JOIN cal ON cal.date = d.date LEFT JOIN cs ON cs.date = d.date "
        "LEFT JOIN oee ON oee.date = d.date LEFT JOIN wf ON wf.date = d.date ORDER BY d.date").format(v=V)


def sql_model_nut():
    """$1 factory, $2 model_code -> id nut material cua model (toi da MODEL_NUT_TOI_DA, id nho truoc, bo DELETED).
    Bo DELETED vi sun_core 05/10: ca 1.576 nut material DELETED co 0 canh, va DJVN1 114 ma co 3 id nho nhat deu
    DELETED trong khi ban song nam sau -> walk chi xuat phat tu nut chet, mat het bang chung model."""
    return ("SELECT n.node_id FROM {v}.kg_node n WHERE n.factory = $1::text AND n.node_type = 'material' "
            "AND n.code = $2::text AND n.state IS DISTINCT FROM 'DELETED' "
            "ORDER BY n.node_id LIMIT {k}").format(v=V, k=int(MODEL_NUT_TOI_DA))


def sql_line_nut():
    """$1 factory, $2 line_code -> id nut line trong kg_node (id nho truoc, toi da LINE_NUT_TOI_DA). Nguoi goi phai
    nhan dung 1 id: 0 hoac >= 2 la loi kem danh sach (khong doan line).
    Bo DELETED (ca-bien muc 4): sun_core 05/10 ca 13 nut line DELETED co 0 dong facts, ma DJVN1 FC01 co 45 DELETED +
    50 RUNNING -> khong loc thi moi cau hoi sau FC01 bi tu choi. GIU HIDDEN: FAC01 13/19 line HIDDEN van co facts."""
    return ("SELECT n.node_id FROM {v}.kg_node n WHERE n.factory = $1::text AND n.node_type = 'line' "
            "AND n.code = $2::text AND n.state IS DISTINCT FROM 'DELETED' "
            "ORDER BY n.node_id LIMIT {k}").format(v=V, k=int(LINE_NUT_TOI_DA))


def _hang_loai(cot):
    """Bieu thuc SQL: hang cua loai nut (phan truoc ':' cua khoa 'loai:id') theo LOAI_UU_TIEN, loai khac sau cung.
    Ten loai la hang so module, khong tu nguoi dung."""
    nhanh = " ".join("WHEN '%s' THEN %d" % (t, i) for i, t in enumerate(LOAI_UU_TIEN))
    return "CASE %s %s ELSE %d END" % (cot, nhanh, len(LOAI_UU_TIEN))


def sql_walk(factory, nut_dau, date_from, date_to, stop_types=STOP_TYPES_MAC_DINH, buoc=WALK_BUOC,
             toi_da=WALK_NUT_TOI_DA):
    """Tap nut di toi tu cac nut dau (UNION cac walk_sql), cat o `toi_da` nut. Luon kem khoang ngay (B40e)."""
    if not nut_dau:
        raise HoiSauError("walk can it nhat mot nut dau")
    parts = ["(%s)" % bsc.walk_sql(factory, t, i, buoc, date_from=date_from, date_to=date_to, stop_types=stop_types)
             for t, i in nut_dau]
    # ORDER BY truoc LIMIT: khong co thi tap nut giu lai khi bi cat doi theo ke hoach Postgres giua cac lan chay.
    # Hang loai truoc (LOAI_UU_TIEN), k sau: k duy nhat sau UNION -> thu tu toan phan, xac dinh
    return "SELECT k FROM (%s) x(k) ORDER BY %s, k LIMIT %d" % (
        " UNION ".join(parts), _hang_loai("split_part(k, ':', 1)"), int(toi_da))


def sql_bang_chung(factory, nut_dau, date_from, date_to):
    """$1 factory, $2 text[] loai nut, $3 text[] ma, $4 date_from, $5 date_to. Dong ra: (node_type, node_id, code,
    toi bool, rel, dau_kia_type, dau_kia_id, n_rows, first_date, last_date, so_nut_walk) — toi CANH_MOI_NGHI_PHAM canh
    / nut, chi canh co dau kia nam trong tap walk va giao khoang ngay. Nut khong canh nao -> mot dong rel NULL.
    so_nut_walk = so nut walk truoc khi cat, toi da WALK_NUT_TOI_DA + 1 (lay du mot nut de biet co bi cat). Khong nut
    nghi pham nao khop kg_node -> mot dong node_type NULL chi mang so_nut_walk."""
    edge = ("e.factory = $1::text AND (e.first_date IS NULL OR e.first_date <= $5::date) "
            "AND (e.last_date IS NULL OR e.last_date >= $4::date)")
    return (
        "WITH wk1 AS ({w}), "
        "wk AS (SELECT k FROM wk1 ORDER BY {hk}, k LIMIT {t}), "
        "dem AS (SELECT count(*) AS n FROM wk1), "
        "s AS (SELECT DISTINCT n.node_type, n.node_id, n.code FROM {v}.kg_node n "
        "JOIN unnest($2::text[], $3::text[]) u(t, c) ON n.node_type = u.t AND n.code = u.c "
        "WHERE n.factory = $1::text) "
        "SELECT s.node_type, s.node_id, s.code, (s.node_type || ':' || s.node_id) IN (SELECT k FROM wk), "
        "e.rel, e.ot, e.oi, e.n_rows, e.first_date, e.last_date, dem.n FROM dem LEFT JOIN s ON true "
        "LEFT JOIN LATERAL ("
        "SELECT x.* FROM (SELECT e.rel, e.src_type AS ot, e.src_id AS oi, e.n_rows, e.first_date, e.last_date "
        "FROM {v}.kg_edge e WHERE " + edge + " AND e.dst_type = s.node_type AND e.dst_id = s.node_id "
        "UNION ALL SELECT e.rel, e.dst_type, e.dst_id, e.n_rows, e.first_date, e.last_date "
        "FROM {v}.kg_edge e WHERE " + edge + " AND e.src_type = s.node_type AND e.src_id = s.node_id) x "
        "WHERE (x.ot || ':' || x.oi) IN (SELECT k FROM wk) "
        "ORDER BY x.last_date DESC NULLS LAST, x.n_rows DESC NULLS LAST, x.rel, x.ot, x.oi LIMIT {c}) e ON true "
        "ORDER BY {hs}, 1, 2, 5, 6, 7").format(w=sql_walk(factory, nut_dau, date_from, date_to,
                                                          toi_da=WALK_NUT_TOI_DA + 1), v=V,
                                               c=int(CANH_MOI_NGHI_PHAM), t=int(WALK_NUT_TOI_DA),
                                               hk=_hang_loai("split_part(k, ':', 1)"),
                                               hs=_hang_loai("s.node_type"))


# ----------------------------------------------------------------------------- cham diem thuan Python
def cham_diem(rows, loai=None):
    """Dong cua sql_cham_diem -> (mau_so {ky, nen, du_mau}, danh sach nghi pham da xep hang, tong so nghi pham).
    `loai` (tuple) chi giu nghi pham cac loai do — cat NGHI_PHAM_TOI_DA va tong tinh rieng tren tap da loc."""
    mau = {True: {"so": None, "ngay": 0, "sp": None}, False: {"so": None, "ngay": 0, "sp": None}}
    tu = {}
    for r in rows:
        kieu, lo, ma, ky = _txt(r[0]), _txt(r[1]), _txt(r[2]), _bool(r[3])
        if kieu == "mau":
            mau[ky] = {"so": _so(r[4]), "ngay": int(_so(r[5]) or 0), "sp": _so(r[6])}
        elif kieu == "tu" and (loai is None or lo in loai):
            k = (lo, ma)
            x = tu.setdefault(k, {True: (0.0, 0), False: (0.0, 0)})
            # '' va NULL la hai nhom trong SQL nhung cung khoa o day (_txt) -> cong don, gan se mat mot nhom
            x[ky] = (x[ky][0] + (_so(r[4]) or 0.0), x[ky][1] + int(_so(r[5]) or 0))
    dm = du_mau(mau[True]["sp"], mau[True]["ngay"]) and du_mau(mau[False]["sp"], mau[False]["ngay"])
    out = []
    for (lo, ma), x in tu.items():
        tk, tn = ty_le(x[True][0], mau[True]["so"]), ty_le(x[False][0], mau[False]["so"])
        out.append({
            "loai": lo, "ma": ma, "id": [],
            "so_ky": x[True][0], "so_nen": x[False][0], "dong_ky": x[True][1], "dong_nen": x[False][1],
            "ty_le_ky": tk, "ty_le_nen": tn,
            "chenh_lech": (tk - tn) if tk is not None and tn is not None else None,
            "he_so": (tk / tn) if tk is not None and tn is not None and tn > 0 else None,
            "co_mau": {"sp_ky": mau[True]["sp"], "ngay_ky": mau[True]["ngay"], "sp_nen": mau[False]["sp"],
                       "ngay_nen": mau[False]["ngay"]},
            "du_mau": dm,
        })
    out.sort(key=_khoa_xep)
    return {"ky": mau[True], "nen": mau[False], "du_mau": dm}, out[:NGHI_PHAM_TOI_DA], len(out)


def _khoa_xep(x):
    # Du mau truoc; trong nhom: chenh lech lon truoc, khong tinh duoc (mau 0) xuong cuoi; hoa thi tu so ky lon truoc;
    # cuoi cung theo (loai, ma) de thu tu co dinh giua cac lan chay
    c = x["chenh_lech"]
    return (not x["du_mau"], c is None, -(c or 0.0), -(x["so_ky"] or 0.0), x["loai"] or "", x["ma"] or "")


def tong_lich(rows, date_from):
    """Dong cua sql_lich -> {ngay: [...] (chi ky xet), ky: tong, nen: tong, chenh: ky - nen}."""
    ngay = []
    tong = {True: [], False: []}
    for r in rows:
        d = {"ngay": _date(r[0]), "co_lich": _bool(r[1]), "phut_ke_hoach": _so(r[2]), "ca": _txt(r[3]),
             "tang_ca": _so(r[4]), "so_cong_doan": int(_so(r[5]) or 0), "so_doan": int(_so(r[6]) or 0),
             "nguoi_truc": _so(r[7]), "ca_truc": _txt(r[8]), "san_luong": _so(r[9])}
        ky = d["ngay"] >= date_from
        tong[ky].append(d)
        if ky:
            ngay.append(d)
    ky, nen = _tong(tong[True]), _tong(tong[False])
    chenh = {}
    for k in ("phut_tb_ngay_co_lich", "tang_ca_tb_ngay", "nguoi_truc_tb_ngay_co_truc"):
        chenh[k] = (ky[k] - nen[k]) if ky[k] is not None and nen[k] is not None else None
    chenh["ca_moi"] = sorted(set(ky["cac_ca"]) - set(nen["cac_ca"]))
    chenh["ca_mat"] = sorted(set(nen["cac_ca"]) - set(ky["cac_ca"]))
    return {"ngay": ngay, "ky": ky, "nen": nen, "chenh": chenh}


def _tong(ds):
    co_lich = [d for d in ds if d["co_lich"]]
    phut = [d["phut_ke_hoach"] for d in ds if d["phut_ke_hoach"] is not None]
    phut_lich = [d["phut_ke_hoach"] for d in co_lich if d["phut_ke_hoach"] is not None]
    tc = [d["tang_ca"] for d in ds if d["tang_ca"] is not None]
    truc = [d for d in ds if d["nguoi_truc"] is not None and d["nguoi_truc"] > 0]
    sl = sum(d["san_luong"] or 0.0 for d in ds)
    sl_truc = sum(d["san_luong"] or 0.0 for d in truc)
    ca = set()
    for d in co_lich:
        ca.update(x for x in (d["ca"] or "").split(",") if x)
    return {
        "so_ngay": len(ds), "ngay_co_lich": len(co_lich),
        "ngay_khong_lich": [d["ngay"] for d in ds if not d["co_lich"]],
        "phut_ke_hoach": sum(phut) if phut else None,
        # Tu va mau cung tap ngay co lich: phut cua ngay khong lich (oee co work_minutes ma calendar khong co doan
        # hop le) cong vao tu ma khong vao mau se thoi phong trung binh
        "phut_tb_ngay_co_lich": (sum(phut_lich) / len(co_lich)) if phut_lich and co_lich else None,
        "tang_ca": sum(tc) if tc else None,
        "tang_ca_tb_ngay": (sum(tc) / len(co_lich)) if tc and co_lich else None,
        "cac_ca": sorted(ca),
        "ngay_co_nguoi_truc": len(truc),
        "nguoi_truc_tb_ngay_co_truc": (sum(d["nguoi_truc"] for d in truc) / len(truc)) if truc else None,
        "san_luong": sl,
        "san_luong_ngay_co_truc": sl_truc,
        # Do phu nhu core_97 / build_core --check: phan san luong roi vao (line, ngay) co nguoi truc. Khong san luong
        # -> None (khong chia 0), van in nhom
        "do_phu_nguoi_truc": (sl_truc / sl) if sl > 0 else None,
    }


# ----------------------------------------------------------------------------- chay
def phan_tich(factory, chi_so, line_id, model_code, date_from, date_to, run):
    """Xem docstring module. `run(sql, params)` -> danh sach dong. Loi dau vao -> HoiSauError truoc khi goi run."""
    d0, d1 = kiem(factory, chi_so, line_id, model_code, date_from, date_to)
    if not callable(run):
        raise HoiSauError("run phai goi duoc: run(sql, params)")
    n0 = nen_tu(d0)
    p = [factory, line_id, model_code, d0, d1, n0]
    rows = run(sql_cham_diem(chi_so), p)
    bo = {True: [0.0, 0], False: [0.0, 0]}
    for r in rows:
        if _txt(r[0]) == "bo":
            b = bo[_bool(r[3])]
            b[0] += _so(r[4]) or 0.0
            b[1] += int(_so(r[5]) or 0)
    rows = [r for r in rows if _txt(r[0]) != "bo"]
    # loi: loi san pham (con) va loi linh kien (met / kg) khac don vi, chung mot bang thi 20 cho bi mot ben chiem het
    # -> hai bang, moi bang cat / tong rieng. dung: equipment va work_station cung phut -> mot bang
    bang_lk = None
    if chi_so == "loi":
        mau, nghi_pham, tong = cham_diem(rows, ("symptom",))
        _m, linh_kien, tong_lk = cham_diem(rows, ("part_material",))
        bang_lk = (linh_kien, tong_lk)
    else:
        mau, nghi_pham, tong = cham_diem(rows)
    lich = tong_lich(run(sql_lich(), p), d0)
    ghi_chu = [GHI_CHU_LINE[chi_so]]
    # BAI56: cung cac ghi chu nguoi dung doc (tu muc 2), dang (ma cau, tham so) de service ghi ba ngon ngu (vi/en/ko)
    ghi_chu_cau = []
    if model_code is not None and chi_so == "loi":
        ghi_chu_cau.append(("hs_loc_model", {"a": bo[True][1] + bo[False][1], "b": bo[True][1], "c": bo[True][0],
                                             "d": bo[False][1], "e": bo[False][0]}))
        ghi_chu.append(
            "Loc model_code: %d dong goc MES (sum rows) loi linh kien (level='part') khong ghi model bi loai (ky %d "
            "dong / qty %g, nen %d dong / qty %g) — khong vao tu so cua nghi pham part_material."
            % (bo[True][1] + bo[False][1], bo[True][1], bo[True][0], bo[False][1], bo[False][0]))

    nut_dau = [("line", line_id)]
    if model_code is not None:
        for r in run(sql_model_nut(), [factory, model_code]):
            nut_dau.append(("material", int(_so(r[0]))))
        if len(nut_dau) == 1:
            # sql_model_nut bo DELETED: model chi con ban chet (hoac khong co) -> walk chi tu line, phai noi ra
            ghi_chu_cau.append(("hs_model_khong_nut", {"m": model_code}))
            ghi_chu.append("Model %s khong co nut dang dung trong do thi (chi ban DELETED hoac khong co) -> bang "
                           "chung chi theo line." % model_code)
    # so_nut / bi_cat: None / False khi khong walk (khong nghi pham co ma)
    walk = {"nut_dau": ["%s:%d" % x for x in nut_dau], "buoc": WALK_BUOC, "tu": d0, "den": d1,
            "stop_types": list(STOP_TYPES_MAC_DINH), "gioi_han_nut": WALK_NUT_TOI_DA, "ms": None,
            "so_nut": None, "bi_cat": False}
    ca_hai = nghi_pham + (bang_lk[0] if bang_lk else [])
    co_ma = [x for x in ca_hai if x["ma"] is not None]
    canh = {}
    if co_ma:
        t0 = time.monotonic()
        rows = run(sql_bang_chung(factory, nut_dau, d0, d1),
                   [factory, [NUT_CUA_LOAI[x["loai"]] for x in co_ma], [x["ma"] for x in co_ma], d0, d1])
        walk["ms"] = round((time.monotonic() - t0) * 1000.0, 1)
        for r in rows:
            dem = _so(r[10]) if len(r) > 10 else None
            if dem is not None:
                walk["so_nut"] = int(min(dem, WALK_NUT_TOI_DA))
                walk["bi_cat"] = dem > WALK_NUT_TOI_DA
            if _txt(r[0]) is None:  # dong chi mang so nut (khong nut nghi pham nao khop kg_node)
                continue
            k = (_txt(r[0]), _txt(r[2]))
            nut = canh.setdefault(k, {})
            i = int(_so(r[1]))
            x = nut.setdefault(i, {"toi": _bool(r[3]), "canh": []})
            if _txt(r[4]) is not None:
                x["canh"].append({"rel": _txt(r[4]), "dau_kia": "%s:%s" % (_txt(r[5]), _txt(r[6])),
                                  "n_rows": _so(r[7]), "tu": _date(r[8]), "den": _date(r[9])})
    for x in ca_hai:
        nt = NUT_CUA_LOAI[x["loai"]]
        nut = canh.get((nt, x["ma"]), {})
        x["id"] = sorted(nut)
        gc = GHI_CHU_LINE[chi_so] if x["ma"] is not None else \
            GHI_CHU_LINE[chi_so] + " Ma NULL = dong fact khong ghi ma, khong co nut graph."
        # Bi cat thi "khong toi" co the chi la nut nam ngoai WALK_NUT_TOI_DA nut giu lai — khong khang dinh khong noi
        if walk["bi_cat"] and any(not v["toi"] for v in nut.values()):
            gc += (" Walk bi cat o %d nut: toi_tu_nut_dau=False co the do cat, khong chac la khong noi."
                   % WALK_NUT_TOI_DA)
        x["bang_chung"] = {
            "tu_so": NGUON[x["loai"]],
            "mau_so": MAU_NGUON[chi_so],
            "khoa": {"factory": factory, "line_id": line_id, "model_code": model_code if chi_so == "loi" else None,
                     "ma": x["ma"], "ky": [d0, d1], "nen": [n0, d0 - datetime.timedelta(days=1)]},
            "cong_thuc": "ty_le = sum(tu) / sum(mau) moi cua so; chenh_lech = ty_le_ky - ty_le_nen",
            "walk": [{"nut": "%s:%d" % (nt, i), "toi_tu_nut_dau": v["toi"], "canh": v["canh"]}
                     for i, v in sorted(nut.items())],
            "ghi_chu": gc,
        }
    if walk["bi_cat"]:
        ghi_chu_cau.append(("hs_walk_cat", {"n": WALK_NUT_TOI_DA, "loai": " > ".join(LOAI_UU_TIEN)}))
        ghi_chu.append("Walk bi cat o %d nut (giu nut %s truoc, roi loai khac, roi theo ma nut): nghi pham "
                       "toi_tu_nut_dau=False co the do cat." % (WALK_NUT_TOI_DA, " > ".join(LOAI_UU_TIEN)))
    out = {
        "nha_may": factory, "chi_so": chi_so, "line_id": line_id, "model_code": model_code,
        "ky": [d0, d1], "nen": [n0, d0 - datetime.timedelta(days=1)],
        "mau_so": dict(mau, nguon=MAU_NGUON[chi_so], nguong={"sp": MIN_SP, "ngay": MIN_NGAY}),
        "nghi_pham": nghi_pham, "so_nghi_pham": tong,
        "lich_nhan_luc": dict(lich, loai="lich_nhan_luc",
                              nguon={"lich": "%s.fact_work_calendar + %s.facts_daily_line_oee.work_minutes" % (V, V),
                                     "nguoi_truc": "%s.fact_line_workforce (line x ngay, khong theo ca)" % V}),
        "walk": walk,
        "ghi_chu": ghi_chu,
        "ghi_chu_cau": ghi_chu_cau,
    }
    if bang_lk is not None:
        out["nghi_pham_linh_kien"], out["so_nghi_pham_linh_kien"] = bang_lk
    return out
