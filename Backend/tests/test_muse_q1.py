# -*- coding: utf-8 -*-
"""MUSE-Q1 — 364 cau Muse da cham dung (fixtures/muse_q1.csv) dua vao tang 1.

Nguon: _data/bao_cao/MUSE-Q1-tester (cau-sach.csv + cham.csv + cham.py). Phan "Sun offline" duoi day chep
nguyen logic cham_sun cua cham.py (bo doc thoi gian, khung gio, ten goi) de ket luan giong het tester; khong
viet lai theo cach khac vi muc dich la giu diem da cham, khong phai cham lai.
Frame branch (E417): a question with a clock frame is scored through the production gate
app._ly_do_chan_ca with a deterministic offline ticket built from CSV columns only (see
offline_ticket); the gate logic is called, never copied.

Cot trang_thai:
  dung            Sun da dung luc cham -> nay sai la LOI (lui).
  cho_viec:<ma>   Sun sai, da co viec sua (B65-8b thoi gian, B65-8 khung gio) -> sai nhu cu thi bo qua, dem;
                  bat ngo dung -> LOI "XPASS" de nho doi trang_thai thanh dung (khong de bang cu mai).
  eval            Khong kiem duoc offline (can LLM/danh muc that) -> chi dem.
Hom nay co dinh 15/10/2026 10:30 +07 (03:30 UTC) qua gio_vn, giong test_thoi_gian_chung.
Khong goi Groq / MES / DB. Chay:  python tests/test_muse_q1.py      (tu thu muc Backend).
"""
import csv
import io
import json
import os
import re
import sys
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta, timezone

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import yaml  # noqa: E402  (PyYAML da la phu thuoc cua Sun: ten_goi_map doc cung file nay)

from app.dw import gio_vn  # noqa: E402
from app.planner import ten_goi_map as tgm  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402
from app.planner import time_expressions as te  # noqa: E402

# The frame branch of cham_sun calls the production gate in app.app, and
# app.settings requires these variables at import time. Pin the same offline
# values as test_b70a_ca so importing the gate never reaches a network, a
# database or an MES endpoint.
_Q1_ENV = {
    "BACKEND": "groq", "API_KEYS": "khoa-thu-muse-q1", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "false",
    "MES_FACTORY_BASE_URLS": json.dumps({"TMS": "http://172.17.0.1:19083", "DJVN": "http://172.17.0.1:19084"}),
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokQ1-DichVu", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://muse_q1:x@127.0.0.1:1/khong_co",
}
os.environ.update(_Q1_ENV)

from app import app as appmod  # noqa: E402  (production gate _ly_do_chan_ca, same import as test_b70a_ca)

CSV_PATH = os.path.join(BACKEND, "tests", "fixtures", "muse_q1.csv")
BAY_GIO = datetime(2026, 10, 15, 3, 30, tzinfo=timezone.utc)   # 10:30 VN thu Nam
T = gio_vn.hom_nay(BAY_GIO)
WK = T - timedelta(days=T.weekday())          # thu Hai 12/10

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


# ------------------------------------------------------------------ tien ich (chep tu cham.py)
def fold(s):
    s = unicodedata.normalize("NFD", s.lower().replace("đ", "d"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def iso(d):
    return d.isoformat()


def clip(a, b):
    return (a, min(b, T))


def mrange(y, m):
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return date(y, m, 1), nxt - timedelta(days=1)


def qrange(y, q):
    a = date(y, 3 * q - 2, 1)
    return a, mrange(y, 3 * q)[1]


# danh muc gia dung tu ten_goi.yaml (khong DB) — cung nguon tester dung cho phan_loai_ma_go
with open(os.path.join(BACKEND, "app", "config", "ten_goi.yaml"), encoding="utf-8") as _fh:
    YAML = yaml.safe_load(_fh)["ten_goi"]
LOAI_Y = {"line": "line", "máy": "may", "model": "model", "vật tư": "vat_tu", "công đoạn": "cong_doan"}
CAT = {}
for _r in YAML:
    _k = LOAI_Y.get(_r["loai"])
    if _k:
        CAT.setdefault(_r["nha_may"], []).append((_k, str(_r["ma"])))
CM = {f: tt.tao_chi_muc_ma(v) for f, v in CAT.items()}


# ------------------------------------------------------------------ oracle moc cua tester (doc lap voi Sun)
# Chi dung o mot nhanh: cau hoi_lai khong co ngay dap an ma oracle van thay moc -> hoi lai vi TEN, bo qua thoi gian.
KOR = [("이번 주", "tuan_nay"), ("지난주", "tuan_truoc"), ("이번 달", "thang_nay"), ("지난달", "thang_truoc"),
       ("어제", "hom_qua"), ("오늘", "hom_nay")]
ENG = [("this week", "tuan_nay"), ("last week", "tuan_truoc"), ("last month", "thang_truoc"),
       ("yesterday", "hom_qua"), ("today", "hom_nay")]
VI = [(r"hom kia", "hom_kia"), (r"hom qua|hom wa|hqua", "hom_qua"), (r"hom nay|sang nay", "hom_nay"),
      (r"tuan nay", "tuan_nay"), (r"tuan truoc|tuan trc", "tuan_truoc"), (r"tuan sau", "tuan_sau"),
      (r"thang nay", "thang_nay"), (r"thang truoc", "thang_truoc"), (r"nua dau nam", "h1"),
      (r"nua cuoi nam ngoai", "h2_ngoai"), (r"nam nay", "nam_nay"), (r"nam ngoai", "nam_ngoai"),
      (r"ngay mai", "tuong_lai"), (r"sang mai", "tuong_lai")]


def doc_moc(cau):
    raw = cau
    f = re.sub(r"(?<![a-z0-9])q(\d)(?![a-z0-9])", r"quy \1", fold(cau))
    ds = []
    for k, nm in KOR:
        if k in raw:
            ds.append(nm)
            raw = raw.replace(k, " ")
    m9 = re.search(r"(\d{1,2})월", raw)
    if m9:
        ds.append(("thang", int(m9.group(1)), None))
    for k, nm in ENG:
        if k in f:
            ds.append(nm)
            f = f.replace(k, " ")
    m = re.search(r"\b(thang|quy) (\d{1,2}) (?:va|voi) \1 (\d{1,2})\b", f)
    if m:
        u, a, b = m.group(1), int(m.group(2)), int(m.group(3))
        f = f.replace(m.group(0), " ")
        if b == a + 1:
            if u == "thang":
                ds.append(("khoang", mrange(2026, a)[0], mrange(2026, b)[1]))
            else:
                ds.append(("khoang", qrange(2026, a)[0], qrange(2026, b)[1]))
        else:
            ds.append(("roi", u, a, b))
    m = re.search(r"tu (\d{1,2})/(\d{1,2}) den (\d{1,2})/(\d{1,2})", f)
    if m:
        a = date(2026, int(m.group(2)), int(m.group(1)))
        b = date(2026, int(m.group(4)), int(m.group(3)))
        f = f.replace(m.group(0), " ")
        ds.append(("khoang", a, b))
    for m in re.finditer(r"(?<![\d/])(\d{4})-(\d{2})-(\d{2})(?!\d)", f):
        ds.append(("ngay", date(int(m.group(1)), int(m.group(2)), int(m.group(3)))))
    f = re.sub(r"\d{4}-\d{2}-\d{2}", " ", f)
    for m in re.finditer(r"(?<![\d/:-])(\d{1,2})[/.\-](\d{1,2})(?![\d/:])", f):
        d_, m_ = int(m.group(1)), int(m.group(2))
        if 1 <= d_ <= 31 and 1 <= m_ <= 12:
            ds.append(("ngay", date(2026, m_, d_)))
    f = re.sub(r"(?<![\d/:-])(\d{1,2})[/.\-](\d{1,2})(?![\d/:])", " ", f)
    for m in re.finditer(r"thang (\d{1,2})/(\d{4})", f):
        ds.append(("thang", int(m.group(1)), int(m.group(2))))
    f = re.sub(r"thang (\d{1,2})/(\d{4})", " ", f)
    for pat, nm in VI:
        for _ in re.finditer(r"(?<![a-z0-9])(?:%s)(?![a-z0-9])" % pat, f):
            ds.append(nm)
        f = re.sub(r"(?<![a-z0-9])(?:%s)(?![a-z0-9])" % pat, " ", f)
    for m in re.finditer(r"(?<![a-z0-9])thang (\d{1,2})(?![\d/])", f):
        ds.append(("thang", int(m.group(1)), None))
    f = re.sub(r"(?<![a-z0-9])thang (\d{1,2})(?![\d/])", " ", f)
    for m in re.finditer(r"(?<![a-z0-9])quy (\d)(?![\d])", f):
        ds.append(("quy", int(m.group(1))))
    f = re.sub(r"(?<![a-z0-9])quy (\d)", " ", f)
    if re.search(r"(?<![a-z0-9])nay(?![a-z0-9])", f):
        ds.append("hom_nay")
    don = {"hom_nay": ("ngay", T), "hom_qua": ("ngay", T - timedelta(1)), "hom_kia": ("ngay", T - timedelta(2)),
           "tuan_nay": ("khoang", WK, WK + timedelta(6)),
           "tuan_truoc": ("khoang", WK - timedelta(7), WK - timedelta(1)),
           "tuan_sau": ("tuong_lai", WK + timedelta(7), WK + timedelta(13)),
           "thang_nay": ("khoang",) + mrange(2026, 10), "thang_truoc": ("khoang",) + mrange(2026, 9),
           "h1": ("khoang", date(2026, 1, 1), date(2026, 6, 30)),
           "h2_ngoai": ("khoang", date(2025, 7, 1), date(2025, 12, 31)),
           "nam_nay": ("khoang", date(2026, 1, 1), date(2026, 12, 31)),
           "nam_ngoai": ("khoang", date(2025, 1, 1), date(2025, 12, 31)),
           "tuong_lai": ("tuong_lai", None, None)}
    out = []
    for d in ds:
        if isinstance(d, str):
            out.append(don[d])
        elif d[0] == "thang":
            n, y = d[1], d[2]
            if y is None:
                y = 2025 if n > 10 else 2026          # luat: thang khong nam lay lan gan nhat da qua
            out.append(("khoang",) + mrange(y, n))
        elif d[0] == "quy":
            out.append(("khoang",) + qrange(2026, d[1]))
        else:
            out.append(d)
    return out


KHUNG = re.compile(r"(?:tu\s+)?(\d{1,2})(?:h(\d{2})?|:(\d{2}))\s*(?:-|~|den)\s*(\d{1,2})(?:h(\d{2})?|:(\d{2}))?", re.I)


def doc_khung(cau):
    return list(KHUNG.finditer(fold(cau)))


# ------------------------------------------------------------------ Sun offline (chep cham_sun cua cham.py)
def sun_ten(r):
    fac = r["nha_may_dang_dung"]
    objs = [x.split(":", 1) for x in filter(None, r["doi_tuong"].split(";"))]
    if not objs:
        return "KHONG", ""
    ra, verdicts, chon = [], [], {}
    t = tgm.tim_ten_goi(r["cau"], fac)
    if fac in CM:
        kq = tt.phan_loai_ma_go(r["cau"], fac, CM[fac], None)
        for c in kq["chon"]:
            chon[c["khoa"]] = c["ma"]
    for l, ma in objs:
        khoa = tt.LOAI_MA[l][2] if l in tt.LOAI_MA else None
        got = t["filters"].get(khoa) or chon.get(khoa)
        if got:
            verdicts.append("DUNG" if got == ma else "SAI")
            if got != ma:
                ra.append("%s=%s (mong %s)" % (khoa, got, ma))
        elif t["mo_ho"]:
            verdicts.append("MO_HO")
        else:
            verdicts.append("KHONG")
    if "SAI" in verdicts:
        return "SAI", "; ".join(ra)
    if verdicts and all(v == "DUNG" for v in verdicts):
        return "DUNG", ""
    return ("MO_HO" if "MO_HO" in verdicts else "KHONG"), "; ".join(ra)


def sun_ten_hoi_lai(r):
    fac, ly = r["nha_may_dang_dung"], r["ly_do"]
    t = tgm.tim_ten_goi(r["cau"], fac)
    kq = tt.phan_loai_ma_go(r["cau"], fac, CM.get(fac), None) if fac in CM else {}
    if "nhieu loai" in ly:
        return ("SUN_DUNG", "") if t["mo_ho"] else ("SUN_SAI", "ten_goi")
    if "khong thay" in ly or "nha may khac" in ly:
        if kq.get("khong_thay"):
            return "SUN_DUNG", ""
        if t["filters"]:
            return "SUN_SAI", "ten_goi"
        return "KHONG_KIEM_DUOC_OFFLINE", "ten_goi"
    return "KHONG_KIEM_DUOC_OFFLINE", ""


def offline_ticket(r):
    """Deterministic offline ticket for the production gate, built ONLY from
    columns already in the CSV. The raw question text is never read to pick a
    tool (no new regex on cau).

    CSV columns -> ticket:
    - loai_cau == "so_lieu" and gio_tu, gio_den, tu_ngay all filled
      -> {"kind": "data", "tool": "san_luong",
          "args": {"time_window": {"start": gio_tu, "end": gio_den, "day": tu_ngay}}}
      Reason: the row records a metric request whose clock window the tester
      already scored (gio_tu/gio_den on tu_ngay). In production the only
      window-served ticket shape is san_luong (app._WINDOW_TOOLS), carrying
      exactly this time_window. The CSV does not record which metric tool the
      LLM picked, but for a so_lieu row both gate answers score the same:
      served -> the point branch in cham_sun still returns SUN_SAI (a
      whole-day number for a framed question); blocked -> KHUNG_CHUA_HO_TRO
      and the so_lieu rule in cham_sun still returns SUN_SAI. Measured on
      this CSV (probe, 17/11): all 19 such rows give gate None with this
      ticket and "chua_co_cong_cu:khung_gio" with any other non-dem_serial
      ticket that carries no window.
    - anything else (in this CSV: the loai_cau == "hoi_lai" frame rows, whose
      doi_tuong and every window column are empty)
      -> None
      Reason: the CSV records no data request to build a ticket from (no
      object, no window), and loai_cau "hoi_lai" records that the expected
      behaviour is an ask-back, not a data answer. The production gate still
      blocks an unserved frame when tool_plan is None (E320), so the gate
      decides from the question plus this absence. Measured: all 18 such
      rows block with "chua_co_cong_cu:khung_gio".
    No frame row in this CSV lacks the columns its rule needs, so no row has
    to move to trang_thai "eval" for a missing ticket field.
    """
    if r["loai_cau"] == "so_lieu" and r["gio_tu"] and r["gio_den"] and r["tu_ngay"]:
        return {"kind": "data", "tool": "san_luong",
                "args": {"time_window": {"start": r["gio_tu"], "end": r["gio_den"], "day": r["tu_ngay"]}}}
    return None


def cham_sun(r):
    """-> (ket luan, tang, sun_ra) giong cham.py: SUN_DUNG / SUN_SAI / KHONG_KIEM_DUOC_OFFLINE."""
    cau, loai = r["cau"], r["loai_cau"]
    els = te.hieu_thoi_gian(cau, T)
    mocs = [x for x in els if x["loai"] == "moc"]
    hl = [x for x in els if x["loai"] == "hoi_lai"]
    ra = "; ".join("%s %s..%s '%s'" % (x["loai"], x.get("from"), x.get("to"), x["text"]) for x in els
                   if x["loai"] != "chia_nhom") or "khong ra moc"
    if doc_khung(cau):
        # E417: score the frame through the production gate, as the app
        # does, instead of inferring support locally. The retired
        # tool_selector.tra_loi_chua_co_cong_cu classification is gone (GS
        # E405); the live gate is app._ly_do_chan_ca, called directly with
        # an offline ticket built from CSV columns only (offline_ticket).
        if appmod._ly_do_chan_ca(cau, offline_ticket(r), {}) == "chua_co_cong_cu:khung_gio":
            # The gate says Sun cannot serve this clock window yet: a
            # number question is wrong (the so_lieu rule below), an ask-back
            # question is right, exactly as the original tester scored
            # KHUNG_CHUA_HO_TRO.
            tg = "KHUNG_CHUA_HO_TRO"
        elif mocs:
            tg = "KHUNG_TRA_SO_CA_NGAY"
        else:
            tg = "KHUNG_KHONG_MOC"
        if loai == "so_lieu":          # mong so theo khung: Sun chua co -> sai cho toi B65-8
            return "SUN_SAI", "khung_gio", tg
        if tg == "KHUNG_TRA_SO_CA_NGAY":
            return "SUN_SAI", "khung_gio", tg
        return "SUN_DUNG", "", tg
    if loai == "cach_dung_mes":
        return "KHONG_KIEM_DUOC_OFFLINE", "", "can phan loai y dinh"
    ten = ""
    if r["doi_tuong"]:
        ten, tn = sun_ten(r)
        if tn:
            ra += "; ten: " + tn
    if r["tu_ngay"]:
        a0, b0 = date.fromisoformat(r["tu_ngay"]), date.fromisoformat(r["den_ngay"])
        if loai == "chua_toi" or a0 > T:
            # ky tuong lai: phai doc ra dung nguyen ky (viec 'chua toi' o tang sau)
            ok = len(mocs) == 1 and not hl and (mocs[0]["from"], mocs[0]["to"]) == (iso(a0), iso(b0))
        else:
            ok = len(mocs) == 1 and not hl and clip(date.fromisoformat(mocs[0]["from"]),
                                                    date.fromisoformat(mocs[0]["to"])) == clip(a0, b0)
        tg = "DUNG" if ok else "SAI"
    elif loai == "chua_toi":
        tg = "DUNG_KY_CHUA_BAO_CHUA_TOI" if len(mocs) == 1 and date.fromisoformat(mocs[0]["from"]) > T else "SAI"
    else:
        dm = doc_moc(cau)
        if dm and dm[0][0] != "roi":
            tg = "BO_QUA"              # cau co moc; dap an hoi_lai vi ten, khong vi thieu moc
        else:
            tg = "SAI" if mocs else "DUNG"
    if tg == "SAI":
        return "SUN_SAI", "thoi_gian", ra
    if ten == "SAI":
        return "SUN_SAI", "ten_goi", ra
    if loai == "chua_toi":
        if tg.startswith("DUNG_KY"):
            return "KHONG_KIEM_DUOC_OFFLINE", "loai_cau", ra
        return "SUN_SAI", "thoi_gian", ra
    if r["doi_tuong"] and ten != "DUNG":
        return "KHONG_KIEM_DUOC_OFFLINE", "ten_goi", ra
    if loai == "hoi_lai" and r["nhom"] == "ten_goi":
        v, tang = sun_ten_hoi_lai(r)
        return v, tang, ra
    return "SUN_DUNG", "", ra


# ma viec -> tang cham.py ghi khi sai: cau cho viec phai sai DUNG tang do, sai tang khac la lui that
TANG_CUA_VIEC = {"B65-8b": "thoi_gian", "B65-8": "khung_gio"}


def doc_csv(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def chay(rows):
    """-> Counter trang thai. Ghi loi qua check()."""
    dem = Counter()
    ids = [r["id"] for r in rows]
    check("id khong trung", len(ids) == len(set(ids)), [i for i, n in Counter(ids).items() if n > 1][:5])
    for r in rows:
        tt_ = (r.get("trang_thai") or "").strip()
        if tt_ == "eval":
            dem["eval"] += 1
            continue
        if tt_ == "dung":
            v, tang, ra = cham_sun(r)
            dem["dung"] += 1
            check("%s dung -> %s %s | %s | %s" % (r["id"], v, tang, r["cau"], ra), v == "SUN_DUNG")
        elif tt_.startswith("cho_viec:"):
            ma = tt_.split(":", 1)[1]
            v, tang, ra = cham_sun(r)
            dem["cho_viec"] += 1
            if v == "SUN_SAI" and tang == TANG_CUA_VIEC.get(ma):
                continue
            if v == "SUN_SAI":
                check("%s cho %s nhung sai tang %s | %s | %s" % (r["id"], ma, tang, r["cau"], ra), False)
            else:
                check("XPASS %s — go khoi cho viec %s (Sun ra %s) | %s" % (r["id"], ma, v, r["cau"]), False)
        else:
            # trang thai la/ rong: khong im lang bo qua, vi cau do se khong duoc kiem
            check("%s trang_thai la %r" % (r["id"], tt_), False)
    return dem


def main():
    goc_hn, goc_bg = gio_vn.hom_nay, gio_vn.bay_gio
    # ham nao trong bo doc tu lay gio (tool_selector cache theo hom_nay) cung thay 15/10 10:30, khong phai gio may
    gio_vn.hom_nay = lambda now=None: goc_hn(now or BAY_GIO)
    gio_vn.bay_gio = lambda now=None: goc_bg(now or BAY_GIO)
    try:
        check("hom nay co dinh 15/10/2026", T == date(2026, 10, 15), T)
        rows = doc_csv(sys.argv[1] if len(sys.argv) > 1 else CSV_PATH)
        check("co cau", len(rows) > 0, len(rows))
        dem = chay(rows)
    finally:
        gio_vn.hom_nay, gio_vn.bay_gio = goc_hn, goc_bg
    n = sum(dem.values())
    print("%s — %d loi / %d ca (CHO VIEC %d, EVAL %d)" % ("DAT" if not fails else "HONG", fails, n,
                                                         dem["cho_viec"], dem["eval"]))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
