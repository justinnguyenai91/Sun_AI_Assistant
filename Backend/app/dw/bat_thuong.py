# -*- coding: utf-8 -*-
"""B12a — NGAY BAT THUONG: baseline nen 28 ngay tren core.facts_daily_* -> CSV de chu SP danh dau su co that / khong.

  python -m app.dw.bat_thuong --xuat ../docs/bat-thuong/ngay-bat-thuong-B12a.csv --tu 2026-07-01 --den 2026-09-30
  python -m app.dw.bat_thuong --kiem ../docs/bat-thuong/ngay-bat-thuong-B12a.csv [--tu 2026-07-01 --den 2026-09-30]
  python -m app.dw.bat_thuong --do-nguong <csv chu SP da danh dau> --tu 2026-07-01 --den 2026-09-30   (B12b)
  python -m app.dw.bat_thuong --canh-bao [--ngay YYYY-MM-DD] [--nguong 10]   (B12b, in "CANH_BAO_SANG: {json}")

Don vi xet: nha may x line x ngay x chi so (CHI_SO). Luat:
  * Ngay HOAT DONG = facts_daily_line_oee co work_minutes (co lich) HOAC out_qty > 0. Chi ngay hoat dong duoc cham va
    vao nen: ngay nghi khong phai "san luong 0" (nen se keo trung vi xuong 0 va moi ngay lam binh thuong thanh "tang").
  * san_luong = out_qty; ty_le_loi_tp = defect_qty_manual / out_qty chi khi out_qty >= OUT_MIN (29 sp, 1 loi la 3 %);
    dung_line_phut = line_loss_minutes chi ngay co lich (khong lich thi line_loss khong co mau so, B03v);
    dung_may_phut = facts_daily_loss scope='machine' is_valid; loi_lk_lan = sum(rows) facts_daily_defect level='part'
    — LUOT GHI, khong cong qty (qty linh kien la m / kg cua tung vat tu, cong lai vo nghia). Hai scope dung KHONG cong
    (kho-du-lieu-MES.md "Hai loai dung").
  * Nen = ngay hoat dong co gia tri trong NEN_NGAY ngay lien truoc, cung line. Co nen khi >= NEN_MIN ngay VA (trung vi >
    0 hoac >= NEN_KHAC0_MIN ngay khac 0). Thieu -> KHONG cham (khong chac thi khong danh dau).
  * Diem = (x - trung vi) / (MAD_K x max(MAD, MAD_TUONG_DOI x trung vi, SAN[chi_so])). San: MAD = 0 (nen phang) thi
    moi lech nho thanh diem vo cuc. Bao |diem| >= NGUONG; san luong hai chieu, loi / dung chi chieu tang.
  * Chon theo |diem| giam dan, tran TRAN_NM moi nha may, TRAN_NM_CS moi nha may x chi so, TRAN_TONG ca file.
  * Gia tri NULL / NaN / vo cuc / AM -> bo ngay do khoi chi so do (ca nen lan cham), dem vao log. Ty le > 1 (loi nhieu
    hon san luong quet) van cham, giu nguyen so, ghi chu (luat 5: khong giau).

Ky: chi thang DA DONG (den < ngay 1 thang hien tai, gio VN) va tu >= moc go-live moi nha may (build_core.GO_LIVE_MONTH):
thang dang mo con nhap bo sung, DJVN truoc 06/2026 la du lieu test. Thieu --tu / --den -> loi (luat 6: khong doan ky).

--kiem tinh lai DOC LAP: trung vi / MAD / diem bang percentile_cont trong SQL (khong qua ham Python cua --xuat), so
tung o voi CSV; kiem BOM, dung lai dung byte, tran, ky, cot su_co_that. Kem --tu/--den thi chon lai bang --xuat va so
tap dong.

Thuan: cac ham tinh nhan `run(sql)` -> list dict (json_agg). Mac dinh chay psql qua BAT_THUONG_CORE_EXEC (sun_reader,
chi doc). Moi so trong CSV tu SQL; khong LLM.
"""
import argparse
import codecs
import csv
import datetime
import io
import json
import logging
import os
import shlex
import subprocess
import sys
import unicodedata
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.dw import build_core as bc
from app.dw import gio_vn
from app.dw.ten_goi import boc_o, mo_o

log = logging.getLogger("bat_thuong")

from app.planner.factory_registry import live_factories  # MUSE-BAI57: nguon duy nhat

V = bc.SUN_CORE_VIEW
# MUSE-BAI57: doc tu factory_registry; noi dung ham dung live_factories() luc chay.
FACTORIES = live_factories()
CHI_SO = ("san_luong", "ty_le_loi_tp", "dung_line_phut", "dung_may_phut", "loi_lk_lan")
DON_VI = {"san_luong": "sp", "ty_le_loi_tp": "sp lỗi/sp", "dung_line_phut": "phút", "dung_may_phut": "phút",
          "loi_lk_lan": "lượt ghi"}
HAI_CHIEU = ("san_luong",)  # nghi / thieu hang lam san luong sut cung la su co; loi / dung giam la tot
# San tuyet doi cua thang do: nen phang (MAD = 0, trung vi nho) thi lech 1 don vi khong duoc thanh diem lon
SAN = {"san_luong": Decimal(10), "ty_le_loi_tp": Decimal("0.005"), "dung_line_phut": Decimal(5),
       "dung_may_phut": Decimal(5), "loi_lk_lan": Decimal(1)}
SO_LE = {"san_luong": 2, "ty_le_loi_tp": 5, "dung_line_phut": 2, "dung_may_phut": 2, "loi_lk_lan": 2}
NGUON = {
    "san_luong": "%s.facts_daily_line_oee.out_qty" % V,
    "ty_le_loi_tp": "%s.facts_daily_line_oee.defect_qty_manual / out_qty (out_qty >= 30)" % V,
    "dung_line_phut": "%s.facts_daily_line_oee.line_loss_minutes (work_minutes không NULL)" % V,
    "dung_may_phut": "%s.facts_daily_loss sum(minutes) scope='machine' is_valid" % V,
    "loi_lk_lan": "%s.facts_daily_defect sum(rows) level='part' (lượt ghi, không cộng qty)" % V,
}
NEN_NGAY = 28
NEN_MIN = 10
NEN_KHAC0_MIN = 5
OUT_MIN = 30
MAD_K = Decimal("1.4826")
MAD_TUONG_DOI = Decimal("0.1")
NGUONG = Decimal("3.5")
TRAN_NM = 30
TRAN_NM_CS = 12
TRAN_TONG = 60
KY_TOI_DA_NGAY = 366
# --kiem: percentile_cont tra double precision -> so voi CSV (da lam tron SO_LE chu so) lech toi nua don vi cuoi
DIEM_LE = 2

COLUMNS = ["stt", "nha_may", "ngay", "line_code", "chi_so", "don_vi", "gia_tri", "trung_vi_nen", "mad_nen",
           "so_ngay_nen", "diem", "huong", "co_lich", "nguon_sql", "ghi_chu", "su_co_that", "ghi_chu_chu_sp"]
# Cot chu SP dien: bo dau + chu thuong phai thuoc tap nay
SU_CO_HOP_LE = ("", "co", "khong")

CORE_EXEC_ENV = "BAT_THUONG_CORE_EXEC"
CORE_EXEC_DEFAULT = "docker exec -i sun_dw psql -U sun_reader -d sun_core"
SQL_TIMEOUT = 600


class BatThuongError(ValueError):
    pass


# ----------------------------------------------------------------------------- ky
def _ngay(s, ten):
    if type(s) is datetime.date:
        return s
    try:
        return datetime.date.fromisoformat(str(s))
    except ValueError:
        raise BatThuongError("%s phai dang YYYY-MM-DD: %r" % (ten, s))


def kiem_ky(tu, den, hom_nay=None):
    """(tu, den) da kiem. Thang chua dong / truoc go-live / thieu -> BatThuongError, khong goi SQL nao."""
    if tu is None or den is None:
        raise BatThuongError("thieu ky: --tu %r --den %r (khong doan ky)" % (tu, den))
    d0, d1 = _ngay(tu, "tu"), _ngay(den, "den")
    if d0 > d1:
        raise BatThuongError("tu %s sau den %s" % (d0, d1))
    if (d1 - d0).days + 1 > KY_TOI_DA_NGAY:
        raise BatThuongError("ky %d ngay, toi da %d" % ((d1 - d0).days + 1, KY_TOI_DA_NGAY))
    hn = hom_nay or gio_vn.hom_nay()
    # Thang cua `den` phai da qua het (luat chung gio_vn, B64-8); "%04d" chu khong strftime: nam < 1000 van du 4 so
    if not gio_vn.thang_da_qua("%04d-%02d" % (d1.year, d1.month), hn):
        raise BatThuongError("den %s thuoc thang chua dong (hom nay %s): chi xet thang da dong" % (d1, hn))
    for fac in live_factories():
        g = bc.go_live_date(fac)
        if g and d0 < datetime.date.fromisoformat(g):
            raise BatThuongError("tu %s truoc moc go-live %s cua %s (du lieu truoc moc la test)" % (d0, g, fac))
    try:
        d0 - datetime.timedelta(days=NEN_NGAY)
    except OverflowError:
        raise BatThuongError("tu %s qua sat date.min" % d0)
    return d0, d1


def _go_live_sql(cot):
    """Dieu kien loai ngay truoc moc go-live (nen cua ngay dau ky cung khong lan vao du lieu test)."""
    parts = []
    for fac in live_factories():
        g = bc.go_live_date(fac)
        if g:
            parts.append("NOT (%s.factory = '%s' AND %s.date < DATE '%s')" % (cot, fac, cot, g))
    return " AND ".join(parts) or "TRUE"


def _loc_nha_may(cot):
    """Bo loc nha may dang IN (...) suy tu live_factories() luc goi.

    Moi ma qua _lit() (co che tham so SQL dang co o sql_kiem: thoat dau ',
    tu choi ky tu dieu khien), khong noi chuoi gia tri chua kiem. Voi 2 nha
    may hien tai tra dung bo loc cu, theo dung thu tu live_factories().
    """
    return "%s.factory IN (%s)" % (cot, ", ".join(_lit(f) for f in live_factories()))


# ----------------------------------------------------------------------------- SQL --xuat
def sql_ngay(tu, den):
    """Moi dong = line x ngay trong [tu - NEN_NGAY, den]. may_co / lk_co: co dong nguon khong (khong co = 0 that, co
    ma minutes NULL = khong biet)."""
    a, b = tu - datetime.timedelta(days=NEN_NGAY), den
    return """SELECT o.factory, o.line_id, o.line_code, o.date, o.work_minutes, o.line_loss_minutes, o.out_qty,
       o.defect_qty_manual, o.night_scan_no_calendar,
       m.so_dong AS may_co, m.phut AS may_phut, d.so_dong AS lk_co, d.lan AS lk_lan
FROM {v}.facts_daily_line_oee o
LEFT JOIN (SELECT factory, line_id, date, count(*) AS so_dong,
                  CASE WHEN count(minutes) = count(*) THEN sum(minutes) END AS phut
           FROM {v}.facts_daily_loss
           WHERE scope = 'machine' AND is_valid AND date BETWEEN DATE '{a}' AND DATE '{b}' AND line_id IS NOT NULL
           GROUP BY 1, 2, 3) m ON m.factory = o.factory AND m.line_id = o.line_id AND m.date = o.date
LEFT JOIN (SELECT factory, line_id, date, count(*) AS so_dong,
                  CASE WHEN count(rows) = count(*) THEN sum(rows) END AS lan
           FROM {v}.facts_daily_defect
           WHERE level = 'part' AND date BETWEEN DATE '{a}' AND DATE '{b}' AND line_id IS NOT NULL
           GROUP BY 1, 2, 3) d ON d.factory = o.factory AND d.line_id = o.line_id AND d.date = o.date
WHERE o.date BETWEEN DATE '{a}' AND DATE '{b}' AND {loc} AND o.line_id IS NOT NULL
  AND {gl}
ORDER BY o.factory, o.line_id, o.date""".format(v=V, a=a, b=b, gl=_go_live_sql("o"), loc=_loc_nha_may("o"))


def sql_bo_qua(tu, den):
    """Dem nguon KHONG vao chi so nao trong ky (de bao, khong giau): dung may / loi LK ngay line khong hoat dong
    (khong co dong line_oee, hoac co ma khong lich va khong san luong) va loi LK line_id NULL."""
    return """WITH o AS (SELECT factory, line_id, date FROM {v}.facts_daily_line_oee
           WHERE date BETWEEN DATE '{a}' AND DATE '{b}' AND (work_minutes IS NOT NULL OR out_qty > 0))
SELECT 'dung_may_phut' AS chi_so, l.factory, count(*) AS so_dong, sum(l.minutes) AS tong
FROM {v}.facts_daily_loss l
WHERE l.scope = 'machine' AND l.is_valid AND l.date BETWEEN DATE '{a}' AND DATE '{b}'
  AND NOT EXISTS (SELECT 1 FROM o WHERE o.factory = l.factory AND o.line_id = l.line_id AND o.date = l.date)
GROUP BY 1, 2
UNION ALL
SELECT 'loi_lk_lan', d.factory, count(*), sum(d.rows)
FROM {v}.facts_daily_defect d
WHERE d.level = 'part' AND d.date BETWEEN DATE '{a}' AND DATE '{b}'
  AND NOT EXISTS (SELECT 1 FROM o WHERE o.factory = d.factory AND o.line_id = d.line_id AND o.date = d.date)
GROUP BY 1, 2
UNION ALL
SELECT 'loi_lk_line_null', d.factory, count(*), sum(d.rows)
FROM {v}.facts_daily_defect d
WHERE d.level = 'part' AND d.date BETWEEN DATE '{a}' AND DATE '{b}' AND d.line_id IS NULL
GROUP BY 1, 2
ORDER BY 1, 2""".format(v=V, a=tu, b=den)


# ----------------------------------------------------------------------------- doc gia tri
def _so(v):
    """Decimal huu han hoac None. NaN / vo cuc / chuoi rong / bool -> None (khong chac -> khong cham)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        d = v if isinstance(v, Decimal) else Decimal(str(v).strip())
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _ngay_dong(v):
    return v if type(v) is datetime.date else datetime.date.fromisoformat(str(v)[:10])


def hoat_dong(r):
    wm, oq = _so(r.get("work_minutes")), _so(r.get("out_qty"))
    return wm is not None and wm >= 0 or oq is not None and oq > 0


def gia_tri(r, cs):
    """Gia tri chi so `cs` cua dong line x ngay `r`; None = khong ap dung / khong chac. Am -> None (dem o goi)."""
    if not hoat_dong(r):
        return None
    oq = _so(r.get("out_qty"))
    if cs == "san_luong":
        x = oq
    elif cs == "ty_le_loi_tp":
        dq = _so(r.get("defect_qty_manual"))
        x = dq / oq if oq is not None and oq >= OUT_MIN and dq is not None else None
    elif cs == "dung_line_phut":
        x = _so(r.get("line_loss_minutes")) if _so(r.get("work_minutes")) is not None else None
    elif cs == "dung_may_phut":
        x = _so(r.get("may_phut")) if r.get("may_co") not in (None, "", 0, "0") else Decimal(0)
    elif cs == "loi_lk_lan":
        x = _so(r.get("lk_lan")) if r.get("lk_co") not in (None, "", 0, "0") else Decimal(0)
    else:
        raise BatThuongError("chi_so la: %r" % (cs,))
    return x if x is not None and x >= 0 else None


def _am(r, cs):
    """Dong hoat dong co gia tri nguon AM o chi so cs (so vo ly, dem vao log)."""
    if not hoat_dong(r):
        return False
    cot = {"san_luong": "out_qty", "ty_le_loi_tp": "defect_qty_manual", "dung_line_phut": "line_loss_minutes",
           "dung_may_phut": "may_phut", "loi_lk_lan": "lk_lan"}[cs]
    x = _so(r.get(cot))
    return x is not None and x < 0


def trung_vi(xs):
    s = sorted(xs)
    n = len(s)
    if n == 0:
        return None
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def cham_mot(x, nen, cs):
    """(diem, trung vi, MAD) hoac None khi nen khong du. nen = list gia tri ngay hoat dong."""
    if x is None or len(nen) < NEN_MIN:
        return None
    med = trung_vi(nen)
    if not (med > 0 or sum(1 for v in nen if v != 0) >= NEN_KHAC0_MIN):
        return None
    mad = trung_vi([abs(v - med) for v in nen])
    thang = MAD_K * max(mad, MAD_TUONG_DOI * med, SAN[cs])
    return (x - med) / thang, med, mad


def la_bat_thuong(diem, cs):
    return abs(diem) >= NGUONG if cs in HAI_CHIEU else diem >= NGUONG


def co_lich(r):
    return "có" if _so(r.get("work_minutes")) is not None else "không"


def ghi_chu(r, cs, x):
    g = []
    if cs == "ty_le_loi_tp" and x is not None and x > 1:
        g.append("tỷ lệ > 1: lỗi ghi nhiều hơn sản lượng quét — số giữ nguyên")
    if r.get("night_scan_no_calendar") in (True, "t", "true"):
        g.append("có quét đêm mà lịch không có ca đêm")
    if _so(r.get("work_minutes")) is None:
        g.append("ngày không có lịch làm việc")
    return "; ".join(g)


def _fmt(x, le):
    """Lam tron nua len, bo so 0 thua, khong bao gio dang mu (1E+3)."""
    if x is None:
        return ""
    q = Decimal(x).quantize(Decimal(1).scaleb(-le), rounding=ROUND_HALF_UP)
    s = format(q, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def cham(rows, tu, den):
    """rows = sql_ngay -> (ung vien bat thuong, thong ke). Ung vien la dict theo COLUMNS (chua stt / chu SP)."""
    chuoi = {}
    for r in rows:
        if r.get("line_id") in (None, ""):
            continue
        r = dict(r, date=_ngay_dong(r["date"]))
        chuoi.setdefault((r["factory"], str(r["line_id"])), {})[r["date"]] = r
    out = []
    tk = {"am": 0, "khong_nen": 0, "da_cham": 0}
    for (fac, _lid), days in sorted(chuoi.items()):
        for d in sorted(days):
            if not tu <= d <= den:
                continue
            r = days[d]
            for cs in CHI_SO:
                if _am(r, cs):
                    tk["am"] += 1
                x = gia_tri(r, cs)
                if x is None:
                    continue
                nen = []
                for k in range(1, NEN_NGAY + 1):
                    rb = days.get(d - datetime.timedelta(days=k))
                    v = gia_tri(rb, cs) if rb is not None else None
                    if v is not None:
                        nen.append(v)
                kq = cham_mot(x, nen, cs)
                if kq is None:
                    tk["khong_nen"] += 1
                    continue
                tk["da_cham"] += 1
                diem, med, mad = kq
                if not la_bat_thuong(diem, cs):
                    continue
                out.append({
                    "nha_may": fac, "ngay": d.isoformat(), "line_code": r.get("line_code") or "", "chi_so": cs,
                    "don_vi": DON_VI[cs], "gia_tri": _fmt(x, SO_LE[cs]), "trung_vi_nen": _fmt(med, SO_LE[cs]),
                    "mad_nen": _fmt(mad, SO_LE[cs]), "so_ngay_nen": str(len(nen)), "diem": _fmt(diem, DIEM_LE),
                    "huong": "tăng" if diem > 0 else "giảm", "co_lich": co_lich(r), "nguon_sql": NGUON[cs],
                    "ghi_chu": ghi_chu(r, cs, x), "_abs": abs(diem)})
    return out, tk


def chon(ung_vien):
    """|diem| giam dan, tran TRAN_NM / TRAN_NM_CS / TRAN_TONG; hoa -> theo khoa de chay lai ra cung file. Ket qua xep
    theo nha may, ngay, line, chi so (chu SP doc theo lich), stt danh tu 1."""
    xep = sorted(ung_vien, key=lambda u: (-u["_abs"], u["nha_may"], u["ngay"], u["line_code"], CHI_SO.index(u["chi_so"])))
    nm, nmcs, out = {}, {}, []
    for u in xep:
        if len(out) >= TRAN_TONG:
            break
        k = (u["nha_may"], u["chi_so"])
        if nm.get(u["nha_may"], 0) >= TRAN_NM or nmcs.get(k, 0) >= TRAN_NM_CS:
            continue
        nm[u["nha_may"]] = nm.get(u["nha_may"], 0) + 1
        nmcs[k] = nmcs.get(k, 0) + 1
        out.append(u)
    out.sort(key=lambda u: (live_factories().index(u["nha_may"]), u["ngay"], u["line_code"], CHI_SO.index(u["chi_so"])))
    res = []
    for i, u in enumerate(out, 1):
        row = {c: u.get(c, "") for c in COLUMNS}
        row["stt"] = str(i)
        res.append(row)
    return res


def xuat(run, tu, den, hom_nay=None):
    """(dong CSV, thong ke). run(sql) -> list dict."""
    d0, d1 = kiem_ky(tu, den, hom_nay)
    rows = run(sql_ngay(d0, d1))
    uv, tk = cham(rows, d0, d1)
    tk["ung_vien"] = len(uv)
    tk["bo_qua"] = run(sql_bo_qua(d0, d1))
    return chon(uv), tk


# ----------------------------------------------------------------------------- B12b: do nguong + canh bao sang
NGUONG_DO = (Decimal("3.5"), Decimal(4), Decimal(5), Decimal(6), Decimal(8), Decimal(10), Decimal(15), Decimal(20))
CHE_DO = (("co_san_luong", ()), ("khong_san_luong", ("san_luong",)))
# Chu SP 10/10 (H22): su_co_that tra loi "su viec co that khong", khong phai "co bat thuong khong" — san luong lech
# van la bat thuong, VAN canh bao, chi ghi loai khac. Hang giu lai (rong) de tat mot chi so khong phai sua ham.
CANH_BAO_BO_CHI_SO = ()
CANH_BAO_TOI_DA_NGAY = 1
# Do 10/10 tren 192 ung vien 07-09/2026 (_data/bao_cao/B12b-do-nguong.md): nguong thap nhat co TB <= 1 canh bao /
# ngay hoat dong o CA HAI nha may, tinh ca san luong: 5 (FAC01 0,93, DJVN1 0,63; 4 -> FAC01 1,25).
NGUONG_CANH_BAO = Decimal(5)
LOAI_SU_CO = "sự cố thật"
LOAI_SO_LIEU = "bất thường số liệu"
LOAI = {cs: LOAI_SO_LIEU if cs == "san_luong" else LOAI_SU_CO for cs in CHI_SO}
GHI_CHU_LOAI = {
    LOAI_SU_CO: "Luật chủ SP 07/10: dừng máy/dừng line/lỗi do người dùng nhập tay là bằng chứng tin cậy nhất.",
    LOAI_SO_LIEU: "Luật chủ SP 07/10: sản lượng lệch thường do in tem/quét trước hoặc sau giờ SX thật — "
                  "bất thường số liệu, chưa chắc là sự cố.",
}
NHAN_COT = ("nha_may", "chi_so", "diem", "su_co_that")


def doc_nhan_bytes(raw):
    """Dong CSV chu SP da danh dau. Khac doc_csv_bytes (--kiem): file qua Excel cua chu SP co the mat BOM / doi
    xuong dong — van doc, vi o day chi can nhan, khong can dung lai dung byte. Thieu cot can -> loi, khong doan."""
    try:
        txt = raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise BatThuongError("CSV nhan khong doc duoc UTF-8: %s" % e)
    data = [r for r in csv.reader(io.StringIO(txt, newline="")) if any(c.strip() for c in r)]
    if not data:
        raise BatThuongError("CSV nhan rong")
    header = [h.strip() for h in data[0]]
    thieu = [c for c in NHAN_COT if c not in header]
    if thieu:
        raise BatThuongError("CSV nhan thieu cot %s" % ", ".join(thieu))
    return [{k: mo_o(v) for k, v in zip(header, r)} for r in data[1:]]


def nhan(v):
    """'co' / 'khong' / None. ' Có ', 'CO', 'Không' deu doc duoc; rong hoac la ('x', 'co?') = chua danh dau —
    khong chac thi khong tinh vao do chinh xac."""
    s = _bo_dau(v if v is not None else "")
    return s if s in ("co", "khong") else None


def vuot(diem, cs, nguong):
    """True / False khi diem doc duoc; None khi diem hong (NaN, rong, chu) hoac chi so la -> dong bi bo, dem rieng.
    Dung diem da lam tron trong CSV (so chu SP / nguoi doc canh bao thay), bien == la vuot nhu la_bat_thuong."""
    if cs not in CHI_SO:
        return None
    d = _so(diem)
    if d is None:
        return None
    return abs(d) >= nguong if cs in HAI_CHIEU else d >= nguong


def nguong_hop_le(v):
    """Decimal huu han > 0; NaN / am / chu -> loi (NaN so sanh Decimal nem loi giua chung, am thi bao moi thu)."""
    d = _so(v)
    if d is None or d <= 0:
        raise BatThuongError("nguong phai la so > 0: %r" % (v,))
    return d


def _ti(a, b):
    return None if not b else Decimal(a) / Decimal(b)


def do_nguong(nhan_rows, ung_vien, nguong_list=NGUONG_DO, so_ngay=None):
    """Bang do nguong (thuan). nhan_rows = CSV chu SP; ung_vien = cham() (KHONG qua chon: tran 60 dong lam sai so
    canh bao / ngay); so_ngay = {nha may: so ngay co hoat dong trong ky} lam mau so — ngay nghi khong co canh bao
    nao, chia theo lich se lam dep so. Moi dong bang: che_do x nguong -> do chinh xac / do phu tren nhan, canh bao
    TB / max moi ngay moi nha may tren ung vien."""
    so_ngay = so_ngay or {}
    hop_le, tk = [], {"co": 0, "khong": 0, "chua_nhan": 0, "bo": 0}
    for r in nhan_rows:
        n = nhan(r.get("su_co_that"))
        cs = (r.get("chi_so") or "").strip()
        if r.get("nha_may") not in live_factories() or vuot(r.get("diem"), cs, Decimal(0)) is None:
            tk["bo"] += 1
            continue
        if n is None:
            tk["chua_nhan"] += 1
            continue
        tk[n] += 1
        hop_le.append((cs, r.get("diem"), n))
    uv = [u for u in ung_vien if u.get("nha_may") in live_factories() and vuot(u.get("diem"), u.get("chi_so"), 0) is not None]
    tk["ung_vien_bo"] = len(ung_vien) - len(uv)
    bang = []
    for ten, bo in CHE_DO:
        for ng in nguong_list:
            ng = nguong_hop_le(ng)
            bao = [n for cs, d, n in hop_le if cs not in bo and vuot(d, cs, ng)]
            dung = bao.count("co")
            nm = {}
            for fac in live_factories():
                dem = {}
                for u in uv:
                    if u["nha_may"] == fac and u["chi_so"] not in bo and vuot(u["diem"], u["chi_so"], ng):
                        dem[u["ngay"]] = dem.get(u["ngay"], 0) + 1
                nd = so_ngay.get(fac) or 0
                nm[fac] = {"tong": sum(dem.values()), "so_ngay": nd, "tb_ngay": _ti(sum(dem.values()), nd),
                           "max_ngay": max(dem.values()) if dem else 0,
                           "ngay_tren_toi_da": sum(1 for v in dem.values() if v > CANH_BAO_TOI_DA_NGAY)}
            # bat_thuong / su_co: KHONG phai do chinh xac canh bao — moi dong CSV deu la bat thuong; "co" chi noi
            # su viec co that (chu SP 10/10)
            bang.append({"che_do": ten, "nguong": ng, "bat_thuong": len(bao), "su_co": dung,
                         "ti_le_su_co": _ti(dung, len(bao)), "phu_su_co": _ti(dung, tk["co"]), "nha_may": nm})
    return bang, tk


def chon_nguong(bang, che_do="co_san_luong", toi_da=CANH_BAO_TOI_DA_NGAY):
    """Nguong thap nhat ma MOI nha may co TB canh bao / ngay <= toi_da. Nha may khong co ngay hoat dong (tb None)
    -> khong do duoc -> khong chon (khong chac thi khong quyet)."""
    for b in sorted((b for b in bang if b["che_do"] == che_do), key=lambda b: b["nguong"]):
        tbs = [b["nha_may"][f]["tb_ngay"] for f in live_factories()]
        if all(t is not None and t <= toi_da for t in tbs):
            return b["nguong"]
    return None


def _pt(x):
    return "—" if x is None else _fmt(x * 100, 1) + "%"


def bang_md(bang, tk):
    out = ["Nhan: %d co, %d khong, %d chua danh dau, %d dong bo (diem hong / chi so la / nha may la)" % (
        tk["co"], tk["khong"], tk["chua_nhan"], tk["bo"]), "",
        "| che do | nguong | dong bat thuong (CSV) | su co that | ti le su co that | phu su co that | " +
        " | ".join("%s TB/ngay | %s max | %s ngay >%d" % (f, f, f, CANH_BAO_TOI_DA_NGAY) for f in live_factories()) + " |",
        "|" + "---|" * (6 + 3 * len(live_factories()))]
    for b in bang:
        o = [b["che_do"], _fmt(b["nguong"], 1), str(b["bat_thuong"]), str(b["su_co"]), _pt(b["ti_le_su_co"]),
             _pt(b["phu_su_co"])]
        for f in live_factories():
            m = b["nha_may"][f]
            o += ["—" if m["tb_ngay"] is None else _fmt(m["tb_ngay"], 2), str(m["max_ngay"]),
                  "%d/%d" % (m["ngay_tren_toi_da"], m["so_ngay"])]
        out.append("| " + " | ".join(o) + " |")
    return "\n".join(out)


def ngay_hoat_dong(rows, tu, den):
    """{nha may: so ngay co it nhat mot line hoat dong trong [tu, den]}."""
    s = {}
    for r in rows:
        if r.get("factory") in live_factories() and r.get("line_id") not in (None, "") and hoat_dong(r):
            d = _ngay_dong(r["date"])
            if tu <= d <= den:
                s.setdefault(r["factory"], set()).add(d)
    return {f: len(v) for f, v in s.items()}


def canh_bao(ung_vien, ngay, nguong=NGUONG_CANH_BAO, bo_chi_so=CANH_BAO_BO_CHI_SO, co_du_lieu=None):
    """Canh bao sang cho mot ngay (thuan). co_du_lieu = tap nha may co hoat dong ngay do (None = coi nhu ca hai):
    nha may khong co du lieu ghi ro "khong co du lieu", khong ghi "khong co canh bao" (thieu khong phai 0)."""
    ngay = _ngay(ngay, "ngay").isoformat()
    nguong = nguong_hop_le(nguong)
    kq = {"ngay": ngay, "nguong": _fmt(nguong, 2), "bo_chi_so": list(bo_chi_so), "nha_may": {}, "tong": 0}
    for fac in live_factories():
        if co_du_lieu is not None and fac not in co_du_lieu:
            kq["nha_may"][fac] = {"so": 0, "muc": [], "thong_diep": "không có dữ liệu ngày này"}
            continue
        muc = [u for u in ung_vien if u.get("nha_may") == fac and u.get("ngay") == ngay
               and u.get("chi_so") not in bo_chi_so and vuot(u.get("diem"), u.get("chi_so"), nguong)]
        muc.sort(key=lambda u: (-abs(_so(u["diem"])), u.get("line_code") or "", CHI_SO.index(u["chi_so"])))
        kq["nha_may"][fac] = {
            "so": len(muc), "thong_diep": "" if muc else "không có cảnh báo",
            "muc": [dict({k: u.get(k, "") for k in ("line_code", "chi_so", "don_vi", "gia_tri", "trung_vi_nen", "diem",
                                                     "huong", "ghi_chu")},
                         loai=LOAI[u["chi_so"]], ghi_chu_loai=GHI_CHU_LOAI[LOAI[u["chi_so"]]]) for u in muc]}
        kq["tong"] += len(muc)
    return kq


def sql_ngay_moi_nhat(truoc):
    """Ngay moi nhat < `truoc` co line ra san luong (sau moc go-live). Kho co ca lich cua ngay mai (work_minutes co,
    out_qty 0 — do 10/10/2026: DJVN1 co dong 10/10 va 11/10) nen 'co lich' khong phai 'co du lieu'; kho co the chua
    co hom qua -> canh bao luon ghi ngay nay."""
    return """SELECT max(o.date) AS ngay FROM {v}.facts_daily_line_oee o
WHERE {loc} AND o.line_id IS NOT NULL AND o.out_qty > 0 AND o.date < DATE '{t}'
  AND {gl}""".format(v=V, t=truoc, gl=_go_live_sql("o"), loc=_loc_nha_may("o"))


def nha_may_co_san_luong(rows, d):
    """Nha may co it nhat mot line ra san luong ngay d: chi lich ma 0 san luong co the la kho chua nap het ngay do,
    ghi "khong co du lieu" an toan hon "khong co canh bao"."""
    return {r.get("factory") for r in rows if r.get("factory") in live_factories() and r.get("line_id") not in (None, "")
            and _ngay_dong(r["date"]) == d and (_so(r.get("out_qty")) or 0) > 0}


def chay_canh_bao(run, ngay=None, nguong=NGUONG_CANH_BAO, hom_nay=None):
    """Canh bao sang tren kho. Khong qua kiem_ky: ngay can bao thuoc thang dang mo — chinh la muc dich; go-live van
    chan trong sql_ngay. Ngay >= hom nay (VN) chua xong -> loi. Kho rong -> ngay None, khong muc nao."""
    nguong = nguong_hop_le(nguong)
    hn = hom_nay or gio_vn.hom_nay()
    if ngay is None:
        r = run(sql_ngay_moi_nhat(hn))
        ngay = r[0].get("ngay") if r else None
        if ngay in (None, ""):
            return {"ngay": None, "nguong": _fmt(nguong, 2), "bo_chi_so": list(CANH_BAO_BO_CHI_SO),
                    "nha_may": {}, "tong": 0, "thong_diep": "kho chưa có dữ liệu"}
    d = _ngay(ngay, "ngay")
    if d >= hn:
        raise BatThuongError("ngay %s chua xong (hom nay %s)" % (d, hn))
    rows = run(sql_ngay(d, d))
    uv, _tk = cham(rows, d, d)
    return canh_bao(uv, d, nguong, co_du_lieu=nha_may_co_san_luong(rows, d))


def chay_do_nguong(run, nhan_rows, tu, den, nguong_list=NGUONG_DO, hom_nay=None):
    d0, d1 = kiem_ky(tu, den, hom_nay)
    rows = run(sql_ngay(d0, d1))
    uv, _tk = cham(rows, d0, d1)
    bang, tk = do_nguong(nhan_rows, uv, nguong_list, ngay_hoat_dong(rows, d0, d1))
    tk["ung_vien"] = len(uv)
    return bang, tk


# ----------------------------------------------------------------------------- CSV
def csv_bytes(rows):
    """UTF-8 BOM (Excel Windows), LF, o nguy hiem boc "'" nhu ten_goi."""
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(COLUMNS)
    for r in rows:
        w.writerow([boc_o(r.get(c, "")) for c in COLUMNS])
    return codecs.BOM_UTF8 + buf.getvalue().encode("utf-8")


def ghi_csv(rows, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as f:
        f.write(csv_bytes(rows))


def doc_csv_bytes(raw):
    """(tieu de, dong dict da mo_o, loi). Khong BOM / sai ma hoa -> loi, khong doan."""
    errs = []
    if not raw.startswith(b"\xef\xbb\xbf"):
        errs.append("file khong co BOM UTF-8")
    try:
        txt = raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        return [], [], errs + ["khong doc duoc UTF-8: %s" % e]
    data = list(csv.reader(io.StringIO(txt, newline="")))
    if not data:
        return [], [], errs + ["file rong"]
    header, body = data[0], data[1:]
    rows = []
    for i, row in enumerate(body, 1):
        if len(row) != len(header):
            errs.append("dong %d: %d o, tieu de %d o" % (i, len(row), len(header)))
        ctl = [c for c in row if any(ord(ch) < 32 and ch not in "\t\r\n" or ord(ch) == 127 for ch in c)]
        if ctl:
            errs.append("dong %d: o co ky tu dieu khien: %r" % (i, ctl[0][:30]))
        rows.append({k: mo_o(v) for k, v in zip(header, row)})
    return header, rows, errs


# ----------------------------------------------------------------------------- --kiem (duong SQL doc lap)
def _lit(s):
    s = str(s)
    if any(ord(c) < 32 or ord(c) == 127 for c in s):
        raise BatThuongError("chuoi co ky tu dieu khien: %r" % s[:30])
    return "'" + s.replace("'", "''") + "'"


def sql_kiem(khoa):
    """khoa = [(stt, nha_may, line_code, ngay, chi_so)] -> moi khoa mot dong: so line_id cua ma, gia tri ngay, trung vi /
    MAD / so ngay / so ngay khac 0 cua nen — TINH BANG percentile_cont, khong dung cham() / trung_vi() cua Python."""
    vals = ",\n  ".join("(%d, %s, %s, DATE %s, %s)" % (int(s), _lit(f), _lit(lc), _lit(d), _lit(cs))
                        for s, f, lc, d, cs in khoa)
    a = min(_ngay(d, "ngay") for _s, _f, _l, d, _c in khoa) - datetime.timedelta(days=NEN_NGAY)
    b = max(_ngay(d, "ngay") for _s, _f, _l, d, _c in khoa)
    return """WITH k(stt, factory, line_code, d, chi_so) AS (VALUES
  {vals}),
lo AS (SELECT o.factory, o.line_id, o.line_code, o.date, o.work_minutes, o.line_loss_minutes, o.out_qty,
              o.defect_qty_manual, o.night_scan_no_calendar
       FROM {v}.facts_daily_line_oee o
       WHERE o.date BETWEEN DATE '{a}' AND DATE '{b}' AND o.line_id IS NOT NULL AND {gl}
         AND (o.factory, o.line_code) IN (SELECT factory, line_code FROM k)),
may AS (SELECT factory, line_id, date, CASE WHEN count(minutes) = count(*) THEN sum(minutes) END AS phut
        FROM {v}.facts_daily_loss WHERE scope = 'machine' AND is_valid AND date BETWEEN DATE '{a}' AND DATE '{b}'
        GROUP BY 1, 2, 3),
lk AS (SELECT factory, line_id, date, CASE WHEN count(rows) = count(*) THEN sum(rows) END AS lan
       FROM {v}.facts_daily_defect WHERE level = 'part' AND date BETWEEN DATE '{a}' AND DATE '{b}'
       GROUP BY 1, 2, 3),
ngay AS (SELECT lo.factory, lo.line_id, lo.date, lo.work_minutes, lo.line_loss_minutes, lo.out_qty,
                lo.defect_qty_manual, lo.night_scan_no_calendar, (may.line_id IS NOT NULL) AS co_may, may.phut, (lk.line_id IS NOT NULL) AS co_lk, lk.lan
         FROM lo LEFT JOIN may USING (factory, line_id, date) LEFT JOIN lk USING (factory, line_id, date)
         WHERE (lo.work_minutes >= 0 AND lo.work_minutes <> 'NaN'::numeric)
            OR (lo.out_qty > 0 AND lo.out_qty <> 'NaN'::numeric)),
gt AS (SELECT n.factory, n.line_id, n.date, x.chi_so, x.v
       FROM ngay n CROSS JOIN LATERAL (VALUES
         ('san_luong', n.out_qty),
         ('ty_le_loi_tp', CASE WHEN n.out_qty >= {omin} AND n.out_qty <> 'NaN'::numeric
                               THEN n.defect_qty_manual / n.out_qty END),
         ('dung_line_phut', CASE WHEN n.work_minutes IS NOT NULL AND n.work_minutes <> 'NaN'::numeric
                                 THEN n.line_loss_minutes END),
         ('dung_may_phut', CASE WHEN n.co_may THEN n.phut ELSE 0 END),
         ('loi_lk_lan', CASE WHEN n.co_lk THEN n.lan ELSE 0 END)) x(chi_so, v)
       WHERE x.v IS NOT NULL AND x.v >= 0 AND x.v <> 'NaN'::numeric),
kl AS (SELECT k.stt, k.factory, k.line_code, k.d, k.chi_so, (SELECT count(DISTINCT lo.line_id) FROM lo
                    WHERE lo.factory = k.factory AND lo.line_code = k.line_code) AS so_line,
              (SELECT min(lo.line_id) FROM lo WHERE lo.factory = k.factory AND lo.line_code = k.line_code) AS line_id
       FROM k),
nen AS (SELECT kl.stt, percentile_cont(0.5) WITHIN GROUP (ORDER BY g.v) AS med, count(*) AS n,
               count(*) FILTER (WHERE g.v <> 0) AS nz
        FROM kl JOIN gt g ON g.factory = kl.factory AND g.line_id = kl.line_id AND g.chi_so = kl.chi_so
                         AND g.date BETWEEN kl.d - {nn} AND kl.d - 1
        GROUP BY kl.stt),
mad AS (SELECT nen.stt, percentile_cont(0.5) WITHIN GROUP (ORDER BY abs(g.v - nen.med)) AS mad
        FROM nen JOIN kl ON kl.stt = nen.stt
        JOIN gt g ON g.factory = kl.factory AND g.line_id = kl.line_id AND g.chi_so = kl.chi_so
                 AND g.date BETWEEN kl.d - {nn} AND kl.d - 1
        GROUP BY nen.stt)
SELECT kl.stt, kl.so_line, x.v AS gia_tri, nen.med, mad.mad, coalesce(nen.n, 0) AS n, coalesce(nen.nz, 0) AS nz,
       (n.work_minutes IS NOT NULL AND n.work_minutes <> 'NaN'::numeric) AS co_lich, n.night_scan_no_calendar
FROM kl
LEFT JOIN gt x ON x.factory = kl.factory AND x.line_id = kl.line_id AND x.chi_so = kl.chi_so AND x.date = kl.d
LEFT JOIN ngay n ON n.factory = kl.factory AND n.line_id = kl.line_id AND n.date = kl.d
LEFT JOIN nen ON nen.stt = kl.stt
LEFT JOIN mad ON mad.stt = kl.stt
ORDER BY kl.stt""".format(vals=vals, v=V, a=a, b=b, gl=_go_live_sql("o"), omin=OUT_MIN, nn=NEN_NGAY)


def _gan(csv_s, x, le):
    """O CSV khop so SQL toi nua don vi cuoi (+ sai so double)."""
    try:
        c = Decimal(csv_s)
    except (InvalidOperation, ValueError):
        return False
    return x is not None and abs(c - Decimal(x)) <= Decimal(1).scaleb(-le) / 2 + Decimal("1e-9")


def _bo_dau(s):
    s = unicodedata.normalize("NFD", str(s).replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn").strip().lower()


def kiem_rows(rows, run, hom_nay=None):
    """Loi cua cac dong CSV (da doc). Moi so tinh lai bang sql_kiem; luat ky / tran / cot doc lap voi --xuat."""
    errs = []
    if not rows:
        return ["file khong co dong nao"]
    hn = hom_nay or gio_vn.hom_nay()
    khoa, seen, nm, nmcs = [], set(), {}, {}
    for i, r in enumerate(rows, 1):
        p = "dong %d" % i
        if r.get("stt") != str(i):
            errs.append("%s: stt %r, phai %d" % (p, r.get("stt"), i))
        f, cs, lc = r.get("nha_may"), r.get("chi_so"), r.get("line_code")
        if f not in live_factories():
            errs.append("%s: nha_may la %r" % (p, f))
            continue
        if cs not in CHI_SO:
            errs.append("%s: chi_so la %r" % (p, cs))
            continue
        try:
            d = datetime.date.fromisoformat(r.get("ngay") or "")
        except ValueError:
            errs.append("%s: ngay %r" % (p, r.get("ngay")))
            continue
        if not lc:
            errs.append("%s: thieu line_code" % p)
            continue
        try:
            kiem_ky(d, d, hn)
        except BatThuongError as e:
            errs.append("%s: %s" % (p, e))
        if (f, d, lc, cs) in seen:
            errs.append("%s: trung khoa %s %s %s %s" % (p, f, d, lc, cs))
        seen.add((f, d, lc, cs))
        nm[f] = nm.get(f, 0) + 1
        nmcs[(f, cs)] = nmcs.get((f, cs), 0) + 1
        if r.get("don_vi") != DON_VI[cs]:
            errs.append("%s: don_vi %r, phai %r" % (p, r.get("don_vi"), DON_VI[cs]))
        if r.get("nguon_sql") != NGUON[cs]:
            errs.append("%s: nguon_sql khac %r" % (p, NGUON[cs]))
        if _bo_dau(r.get("su_co_that", "")) not in SU_CO_HOP_LE:
            errs.append("%s: su_co_that %r (de trong / co / khong)" % (p, r.get("su_co_that")))
        khoa.append((i, f, lc, d.isoformat(), cs))
    if len(rows) > TRAN_TONG:
        errs.append("%d dong > tran %d" % (len(rows), TRAN_TONG))
    errs += ["%s: %d dong > tran %d" % (f, n, TRAN_NM) for f, n in sorted(nm.items()) if n > TRAN_NM]
    errs += ["%s %s: %d dong > tran %d" % (f, c, n, TRAN_NM_CS) for (f, c), n in sorted(nmcs.items())
             if n > TRAN_NM_CS]
    if not khoa:
        return errs
    try:
        kq = {int(x["stt"]): x for x in run(sql_kiem(khoa))}
    except BatThuongError as e:
        return errs + [str(e)]
    for i, f, lc, d, cs in khoa:
        r, s, p = rows[i - 1], kq.get(i), "dong %d (%s %s %s %s)" % (i, f, d, lc, cs)
        if s is None:
            errs.append("%s: SQL kiem khong tra dong" % p)
            continue
        if int(s.get("so_line") or 0) != 1:
            errs.append("%s: line_code ung %s line_id trong kho (phai 1)" % (p, s.get("so_line")))
            continue
        x, med, mad, n, nz = _so(s.get("gia_tri")), _so(s.get("med")), _so(s.get("mad")), int(s["n"]), int(s["nz"])
        le = SO_LE[cs]
        if x is None:
            errs.append("%s: kho khong co gia tri ngay nay (ngay khong hoat dong / NULL / am)" % p)
            continue
        if n < NEN_MIN or med is None or not (med > 0 or nz >= NEN_KHAC0_MIN):
            errs.append("%s: nen khong du (%d ngay, trung vi %s, %d ngay khac 0)" % (p, n, med, nz))
            continue
        if not _gan(r.get("gia_tri"), x, le):
            errs.append("%s: gia_tri CSV %r, kho %s" % (p, r.get("gia_tri"), _fmt(x, le)))
        if not _gan(r.get("trung_vi_nen"), med, le):
            errs.append("%s: trung_vi_nen CSV %r, kho %s" % (p, r.get("trung_vi_nen"), _fmt(med, le)))
        if not _gan(r.get("mad_nen"), mad, le):
            errs.append("%s: mad_nen CSV %r, kho %s" % (p, r.get("mad_nen"), _fmt(mad, le)))
        if r.get("so_ngay_nen") != str(n):
            errs.append("%s: so_ngay_nen CSV %r, kho %d" % (p, r.get("so_ngay_nen"), n))
        thang = MAD_K * max(mad, MAD_TUONG_DOI * med, SAN[cs])
        diem = (x - med) / thang
        if not _gan(r.get("diem"), diem, DIEM_LE):
            errs.append("%s: diem CSV %r, tinh lai %s" % (p, r.get("diem"), _fmt(diem, DIEM_LE)))
        # nguong co sai so double cua percentile_cont: dong sat 3,5 khong bi bao gia
        nguong = NGUONG - Decimal("1e-9")
        if not (abs(diem) >= nguong if cs in HAI_CHIEU else diem >= nguong):
            errs.append("%s: diem %s chua toi nguong %s (%s)" % (p, _fmt(diem, DIEM_LE), NGUONG,
                                                                "hai chieu" if cs in HAI_CHIEU else "chi tang"))
        h = "tăng" if diem > 0 else "giảm"
        if r.get("huong") != h:
            errs.append("%s: huong %r, phai %r" % (p, r.get("huong"), h))
        cl = "có" if s.get("co_lich") in (True, "t", "true") else "không"
        if r.get("co_lich") != cl:
            errs.append("%s: co_lich %r, kho %r" % (p, r.get("co_lich"), cl))
        gc = ghi_chu({"work_minutes": 1 if cl == "có" else None,
                      "night_scan_no_calendar": s.get("night_scan_no_calendar")}, cs, x)
        if r.get("ghi_chu") != gc:
            errs.append("%s: ghi_chu %r, phai %r" % (p, r.get("ghi_chu"), gc))
    return errs


def kiem_file(path, run, tu=None, den=None, hom_nay=None):
    """Loi cua file CSV (rong = DAT)."""
    with open(path, "rb") as fh:
        raw = fh.read()
    header, rows, errs = doc_csv_bytes(raw)
    if header and header != COLUMNS:
        return errs + ["tieu de %r, phai %r" % (header, COLUMNS)]
    if not header:
        return errs
    # dung lai tu chinh noi dung doc duoc: lech byte = file bi sua tay ngoai Excel / sai boc o / CRLF
    lai = csv_bytes(rows)
    if lai != raw:
        errs.append("dung lai CSV khong ra dung byte (%d vs %d byte) — sai boc o / xuong dong / BOM" %
                    (len(lai), len(raw)))
    errs += kiem_rows(rows, run, hom_nay)
    if tu is not None or den is not None:
        moi, _tk = xuat(run, tu, den, hom_nay)
        khoa_moi = [(r["nha_may"], r["ngay"], r["line_code"], r["chi_so"]) for r in moi]
        khoa_cu = [(r.get("nha_may"), r.get("ngay"), r.get("line_code"), r.get("chi_so")) for r in rows]
        if khoa_moi != khoa_cu:
            thua, thieu = set(khoa_cu) - set(khoa_moi), set(khoa_moi) - set(khoa_cu)
            errs.append("tap dong khac --xuat %s..%s: thua %d %s, thieu %d %s" % (
                tu, den, len(thua), sorted(thua)[:3], len(thieu), sorted(thieu)[:3]))
    return errs


# ----------------------------------------------------------------------------- chay psql
def run_psql(sql):
    """psql chi doc qua BAT_THUONG_CORE_EXEC; ket qua json_agg, so giu Decimal (khong qua float)."""
    args = shlex.split(os.getenv(CORE_EXEC_ENV, "").strip() or CORE_EXEC_DEFAULT)
    body = ("BEGIN READ ONLY;\nSET LOCAL statement_timeout = '%ds';\n"
            "SELECT coalesce(json_agg(t), '[]') FROM (\n%s\n) t;\nCOMMIT;\n" % (SQL_TIMEOUT, sql))
    p = subprocess.run(args + ["-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-f", "-"], input=body,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=SQL_TIMEOUT + 60)
    if p.returncode != 0:
        raise RuntimeError("psql thoat %d: %s" % (p.returncode, (p.stderr or "").strip()[-500:]))
    return json.loads(p.stdout.strip() or "[]", parse_float=Decimal, parse_int=Decimal)


def main(argv=None, run=None, hom_nay=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--xuat", metavar="CSV")
    g.add_argument("--kiem", metavar="CSV")
    g.add_argument("--do-nguong", metavar="CSV_NHAN", help="CSV chu SP da danh dau su_co_that (B12b)")
    g.add_argument("--canh-bao", action="store_true", help="in mot dong CANH_BAO_SANG: {json} (B12b)")
    ap.add_argument("--tu", metavar="YYYY-MM-DD")
    ap.add_argument("--den", metavar="YYYY-MM-DD")
    ap.add_argument("--ngay", metavar="YYYY-MM-DD", help="--canh-bao: mac dinh ngay moi nhat co du lieu trong kho")
    ap.add_argument("--nguong", metavar="SO[,SO...]", help="--do-nguong: danh sach; --canh-bao: mot so")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run = run or run_psql
    try:
        ds_nguong = [nguong_hop_le(x) for x in a.nguong.split(",")] if a.nguong else None
        if a.canh_bao:
            if ds_nguong is not None and len(ds_nguong) != 1:
                raise BatThuongError("--canh-bao nhan mot nguong")
            kq = chay_canh_bao(run, a.ngay, ds_nguong[0] if ds_nguong else NGUONG_CANH_BAO, hom_nay)
            print("CANH_BAO_SANG: " + json.dumps(kq, ensure_ascii=False, sort_keys=True))
            return 0
        if a.do_nguong:
            with open(a.do_nguong, "rb") as f:
                nhan_rows = doc_nhan_bytes(f.read())
            bang, tk = chay_do_nguong(run, nhan_rows, a.tu, a.den, ds_nguong or NGUONG_DO, hom_nay)
            print("Ky %s..%s, ung vien %d (cham, chua qua tran)" % (a.tu, a.den, tk["ung_vien"]))
            print(bang_md(bang, tk))
            for che_do, _bo in CHE_DO:
                ng = chon_nguong(bang, che_do)
                print("NGUONG_CHON %s (TB <= %d canh bao/ngay/nha may): %s" % (
                    che_do, CANH_BAO_TOI_DA_NGAY, "khong co" if ng is None else _fmt(ng, 2)))
            return 0
        if a.xuat:
            rows, tk = xuat(run, a.tu, a.den, hom_nay)
            log.info("da cham %d (line x ngay x chi so), khong du nen %d, gia tri am bo %d, ung vien %d, chon %d",
                     tk["da_cham"], tk["khong_nen"], tk["am"], tk["ung_vien"], len(rows))
            for b in tk["bo_qua"]:
                log.info("khong vao chi so: %s %s %s dong (tong %s)", b.get("factory"), b.get("chi_so"),
                         b.get("so_dong"), b.get("tong"))
            ghi_csv(rows, a.xuat)
            log.info("ghi %d dong -> %s", len(rows), a.xuat)
            path = a.xuat
        else:
            if (a.tu is None) != (a.den is None):
                raise BatThuongError("--kiem: --tu va --den di cung nhau")
            path = a.kiem
        errs = kiem_file(path, run, a.tu if a.kiem else None, a.den if a.kiem else None, hom_nay)
    except BatThuongError as e:
        log.error("%s", e)
        return 2
    except OSError as e:
        log.error("%s", e)
        return 1
    for e in errs:
        log.error("SAI %s", e)
    log.info("kiem %s: %d loi", path, len(errs))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
