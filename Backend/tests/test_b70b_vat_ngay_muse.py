# -*- coding: utf-8 -*-
"""B70b (MUSE-C16) — khung gio VAT NGAY "tu 22h hom qua den 6h sang nay".
Chay: python tests/test_b70b_vat_ngay_muse.py  (tu thu muc Backend).
Chi stdlib + app. In DAT/HONG, exit 1 khi hong.
"""
import io
import os
import re
import sys
# CT4e: nguong thoi gian do bang CPU cua chinh tien trinh (process_time): ReDoS/hieu nang la ton CPU; dong ho tuong
# cham theo tai may (tang 1 song song) -> do gia. Ngu/doi khong tinh, vong lap backtrack van tinh du.
import time
from datetime import date, datetime

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import gio_vn
from app.planner import khung_vat_ngay as kv
from app.planner import time_expressions as te

TODAY = date(2026, 10, 20)
BG = datetime(2026, 10, 20, 12, 0, tzinfo=gio_vn.VN)
fails = 0
total = 0

def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))

def moc(cau, bg=BG):
    return kv.doc_khung_vat_ngay(cau, TODAY, bg)

def la_moc(r, gio_tu="22:00", gio_den="06:00", den_chua=False):
    return (isinstance(r, dict) and r.get("loai") == "moc"
        and r.get("from") == "2026-10-19" and r.get("to") == "2026-10-20"
        and r.get("gio_tu") == gio_tu and r.get("gio_den") == gio_den
        and r.get("tu") == datetime(2026, 10, 19, int(gio_tu[:2]), int(gio_tu[3:]), tzinfo=gio_vn.VN)
        and r.get("den") == datetime(2026, 10, 20, int(gio_den[:2]), int(gio_den[3:]), tzinfo=gio_vn.VN)
        and r.get("to") == (datetime.fromisoformat(r["from"]) + __import__("datetime").timedelta(days=1)).date().isoformat()
        and r.get("tu").tzinfo is gio_vn.VN and r.get("den").tzinfo is gio_vn.VN
        and isinstance(r.get("span"), tuple) and isinstance(r.get("text"), str)
        and r.get("den_chua_toi") == den_chua)

# --- moc 19/22:00 -> 20/06:00 ---
MOCS = [
    "từ 22h hôm qua đến 6h sáng nay",
    "22:00 yesterday to 06:00 today",
    "어제 22시부터 오늘 6시까지",
    "from 10pm yesterday until 6am this morning",
    "tu 22h hom qua toi 6h sang nay",
    "từ 10h tối hôm qua đến 6h sáng hôm nay",
    "TỪ 22H HÔM QUA ĐẾN 6H SÁNG NAY",
    "từ 22:30 hôm qua tới 05:45 hôm nay",
    "từ 22h ngày 19/10 đến 6h ngày 20/10",
    "from 22:00 on 19/10 to 06:00 on 20/10",
    "어제 오후 10시부터 오늘 오전 6시까지",
    "어제 22시~오늘 6시",
]
for s in MOCS:
    r = moc(s)
    if "22:30" in s:
        check("moc " + s, la_moc(r, "22:30", "05:45"), r)
    else:
        check("moc " + s, la_moc(r), r)

# --- hoi_lai ---
def la_hoi(r, ly):
    return isinstance(r, dict) and r.get("loai") == "hoi_lai" and r.get("ly_do") == ly and isinstance(r.get("span"), tuple)

for s in ["22h-6h", "sản lượng từ 22h đến 6h hôm qua", "từ 22h hôm qua đến 6h"]:
    check("thieu_ngay " + s, la_hoi(moc(s), "thieu_ngay"), moc(s))
for s in ["từ 22h sáng hôm qua đến 6h hôm nay", "từ 10h đêm qua đến 6h sáng nay"]:
    check("buoi " + s, la_hoi(moc(s), "buoi_mau_thuan"), moc(s))
for s in ["từ 22h hôm kia đến 6h hôm nay", "từ 6h hôm nay đến 22h hôm qua", "từ 8h hôm qua đến 10h hôm nay"]:
    check("khoang " + s, la_hoi(moc(s), "khoang_khong_hop_le"), moc(s))
r = moc("từ 22h hôm nay đến 6h ngày mai")
check("ngay mai hoi_lai", isinstance(r, dict) and r.get("loai") == "hoi_lai", r)
r = moc("từ 22h hôm qua đến 6h hôm nay, 1h-2h hôm qua")
check("nhieu_khung", la_hoi(r, "nhieu_khung"), r)
r = moc("từ 22h hôm nay đến 6h ngày 21/10")
check("21/10 hoi_lai", isinstance(r, dict) and r.get("loai") == "hoi_lai" and r.get("ly_do") == "khoang_khong_hop_le", r)
r = moc("từ 22h hôm qua đến 6h hôm nay", datetime(2026, 10, 19, 21, 0, tzinfo=gio_vn.VN))
check("gio_chua_toi", la_hoi(r, "gio_chua_toi"), r)
r = moc("model 22H-6H")
check("model khong moc", r is None or (isinstance(r, dict) and r.get("loai") == "hoi_lai"), r)
r = moc("từ 22h hôm qua đến 6h sáng nay", datetime(2026, 10, 20, 3, 0, tzinfo=gio_vn.VN))
check("den_chua_toi", la_moc(r, den_chua=True), r)

# --- None ---
for s in ["sản lượng 7h-9h hôm qua", "từ 7h hôm nay đến 9h hôm nay", "sản lượng line CA01 hôm qua", "", "   "]:
    check("none " + s, moc(s) is None, moc(s))
for bad in [None, 123, b"abc"]:
    check("none %r" % (bad,), moc(bad) is None, moc(bad))

# --- KHONG doi bo doc chung (>= 40 cau khung trong ngay) ---
TRONG_NGAY = ["lỗi 19:04-20:04 hôm qua", "sản lượng 7h-9h hôm qua",
    "từ 7h hôm nay đến 9h hôm nay", "lỗi từ 1/9 đến 15/9",
    "sản lượng hôm nay", "lỗi hôm qua", "sản lượng tuần này"]
try:
    import b65_8f_corpus as corpus_mod
except ImportError:
    corpus_mod = None
if corpus_mod is not None:
    for q, _n in corpus_mod.corpus()[:60]:
        TRONG_NGAY.append(q)
seen = []
for q in TRONG_NGAY:
    if q not in seen:
        seen.append(q)
TRONG_NGAY = seen[:60]
check("khong_doi >= 40", len(TRONG_NGAY) >= 40, len(TRONG_NGAY))
import copy
for q in TRONG_NGAY:
    truoc = copy.deepcopy(te.hieu_thoi_gian(q, TODAY))
    r = moc(q)
    sau = te.hieu_thoi_gian(q, TODAY)
    check("khong_doi yaml " + q[:40], truoc == sau, (truoc, sau))
    check("khong moc trong ngay " + q[:40], r is None or (isinstance(r, dict) and r.get("loai") != "moc"), r)

# --- ReDoS ---
for big, ten in [("22h " * 25000, "22h lap"), ("từ 22h hôm qua đến " * 5000, "khung dai"), ("a" * 100000, "a dai")]:
    t0 = time.process_time()
    moc(big)
    dt = time.process_time() - t0
    check("redos %s < 0.5s (%0.2fs)" % (ten, dt), dt < 0.5, dt)
import yaml as _yaml
from pathlib import Path as _Path
_doc = _yaml.safe_load(_Path(BACKEND, "app", "config", "time_expressions.yaml").read_text(encoding="utf-8"))
_mac = {str(k): str(v) for k, v in (_doc.get("macros") or {}).items()}
_vat = _doc.get("time_window_vat_ngay") or {}
_pats = []
for _lang in ("vi", "en", "ko"):
    for _p in ((_vat.get("noi") or {}).get(_lang) or []):
        _s = str(_p)
        for _k, _v in _mac.items():
            _s = _s.replace("@%s@" % _k, _v)
        _pats.append(re.compile(_s, re.IGNORECASE))
for _nb in _vat.get("ngay_buoi") or []:
    _s = str(_nb.get("mau") or "")
    for _k, _v in _mac.items():
        _s = _s.replace("@%s@" % _k, _v)
    _pats.append(re.compile(_s, re.IGNORECASE))
for _big, _ten in [("a" * 100000, "yaml a dai"), ("22h " * 25000, "yaml 22h")]:
    _t0 = time.process_time()
    for _pp in _pats:
        _pp.search(_big)
    _dt = time.process_time() - _t0
    check("redos yaml %s < 0.5s (%0.2fs)" % (_ten, _dt), _dt < 0.5, _dt)

# --- dot bien (ghi nhan, khong lam hong code that) ---
print("DOT BIEN: (a)..(g) deu phai HONG khi sua code theo mo ta de-bai (kiem tay)")

print("DAT — 0 loi / %d ca" % total if fails == 0 else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(0 if fails == 0 else 1)

