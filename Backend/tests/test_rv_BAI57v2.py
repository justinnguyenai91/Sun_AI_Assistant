# -*- coding: utf-8 -*-
"""MUSE-R-BAI57v2 — cham cheo BAI57v2 (M1, khong viet lai san pham).

Kiem, bang hanh vi (khong chep regex/bang cua san pham):
  (a) 2 nha may: raw_mac_dinh / sql_ngay / sql_ngay_moi_nhat y het goc.
  (b) Gia lap nha may thu ba (HAI/FAC99, cach mo phong cua test_bai57)
      thi ca 3 cho tren thay nha may moi.
  (c) SQL: mot monkeypatch ma nha may chua dau nhay -> bo loc IN thoat
      dau nhay (''), khong breakout; _lit tu choi ky tu dieu khien.
  (d) Ratchet mo rong: tai dung helper _vi_pham_trong_nguon cua chinh
      test_bai57.py (exec doan truoc muc (a), khong chay toan bo test do,
      khong sao chep logic cua no) tren 6 dang khai tay moi + 3 dang hop le.
      Test nay DO tren ban truoc v2 (ratchet hep, IN cung, raw cung) va
      XANH tren ban v2. Hai dang lot da biet (noi chuoi bang +, chuoi
      khong trich dan) KHONG dua vao day vi khong phai yeu cau cua de v2
      va tac gia da khai trong XONG.txt; xem REVIEW.md.

Chay: python tests/test_rv_BAI57v2.py (tu thu muc Backend; khong MES / DB)
"""
import datetime
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


HERE = os.path.dirname(os.path.abspath(__file__))

try:
    from app.planner import factory_registry as fr
    from app.dw import load_raw as lr
    from app.dw import danh_muc_man_hinh as dm
    from app.dw import bat_thuong as bt
    CO_NGUON = hasattr(fr, "LIVE_MAP") and hasattr(fr, "live_factories")
except Exception as e:
    print("SAI  import nguon chung:", e)
    CO_NGUON = False

if not CO_NGUON:
    check("co LIVE_MAP (nguon duy nhat)", False)
else:
    c0, c1 = fr.live_factories()
    d = datetime.date(2026, 10, 20)
    # --- (a) sanity 2 nha may ---
    goc_list, goc_newest = lr.list_dbs, lr.newest_db
    try:
        lr.list_dbs = lambda: ["raw_tms_20260101", "raw_djvn_20260101"]
        lr.newest_db = lambda names, src: ("raw_%s_20260101" % src) if src in ("tms", "djvn") else None
        check("sanity 2 nha may: raw_mac_dinh", dm.raw_mac_dinh() == {c0: "raw_tms_20260101", c1: "raw_djvn_20260101"})
    finally:
        lr.list_dbs, lr.newest_db = goc_list, goc_newest
    check("sanity 2 nha may: sql_ngay IN 2 ma", ("o.factory IN ('%s', '%s')" % (c0, c1)) in bt.sql_ngay(d, d))
    check("sanity 2 nha may: sql_ngay_moi_nhat IN 2 ma", ("o.factory IN ('%s', '%s')" % (c0, c1)) in bt.sql_ngay_moi_nhat(datetime.date(2026, 10, 21)))
    # --- (b) nha may thu ba ---
    try:
        fr.LIVE_MAP["HAI"] = "FAC99"
        lr.list_dbs = lambda: ["raw_tms_20260101", "raw_djvn_20260101", "raw_hai_20260101"]
        lr.newest_db = lambda names, src: ("raw_%s_20260101" % src) if src in ("tms", "djvn", "hai") else None
        check("3 nha may: raw_mac_dinh thay FAC99", dm.raw_mac_dinh().get("FAC99") == "raw_hai_20260101")
        check("3 nha may: sql_ngay loc FAC99", "FAC99" in bt.sql_ngay(d, d))
        check("3 nha may: sql_ngay_moi_nhat loc FAC99", "FAC99" in bt.sql_ngay_moi_nhat(datetime.date(2026, 10, 21)))
    finally:
        fr.LIVE_MAP.pop("HAI", None)
        lr.list_dbs, lr.newest_db = goc_list, goc_newest
    # --- (c) SQL dau nhay, chi 1 monkeypatch (nhu de L2 yeu cau) ---
    goc_lf = bt.live_factories
    try:
        doc = c0 + "' OR '1'='1"
        bt.live_factories = lambda: (doc,)
        sql_doc = bt.sql_ngay(d, d)
        check("SQL nhay: IN thoat ''", ("'' OR ''1''" in sql_doc))
        check("SQL nhay: khong breakout", ("factory = '%s' OR" % c0) not in sql_doc)
    finally:
        bt.live_factories = goc_lf
    try:
        bt._lit("A\x01B")
        check("SQL nhay: _lit tu choi ky tu dieu khien", False)
    except Exception:
        check("SQL nhay: _lit tu choi ky tu dieu khien", True)
    # --- (d) ratchet mo rong, qua helper cua test_bai57 ---
    try:
        p57 = os.path.join(HERE, "test_bai57.py")
        txt57 = open(p57, encoding="utf-8").read()
        moc = "# ---------------------------------------------------------------- (a) ratchet"
        assert moc in txt57
        ns = {"__file__": p57, "__name__": "rv_bai57v2_prefix"}
        prefix = txt57.split(moc)[0].replace('sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")', '')
        exec(compile(prefix, p57, "exec"), ns)
        vp = ns.get("_vi_pham_trong_nguon")
        assert callable(vp)
        bad = {
            "ratchet: tuple long 3 tang": "def _rv_probe():\n    X = (((\"%s\",),), ((\"%s\",),))" % (c0, c1),
            "ratchet: set trong dict": "def _rv_probe():\n    X = {\"a\": {\"%s\", \"%s\"}}" % (c0, c1),
            "ratchet: f-string SQL": "def _rv_probe():\n    S = f\"WHERE factory IN ('%s', '%s')\"" % (c0, c1),
            "ratchet: SQL nhieu dong": "def _rv_probe():\n    S = \"WHERE factory IN (\\n '%s',\\n '%s'\\n)\"" % (c0, c1),
            "ratchet: x in tuple": "def _rv_probe(x=None):\n    if x in (\"%s\", \"%s\"):\n        return 1\n    return 0" % (c0, c1),
            "ratchet: listcomp tren hang": "def _rv_probe():\n    return [c for c in (\"%s\", \"%s\")]" % (c0, c1),
        }
        for ten, doan in bad.items():
            check(ten, bool(vp(doan)))
        good = {
            "ratchet khong bat: mot ma": "def _rv_probe():\n    X = (\"%s\", \"x\")\n    S = \"WHERE factory = '%s'\"" % (c0, c0),
            "ratchet khong bat: cach nhau bang tu": "def _rv_probe():\n    S = \"'%s' hoac '%s'\"" % (c0, c1),
            "ratchet khong bat: cach nhau bang /": "def _rv_probe():\n    S = \"'%s' / '%s'\"" % (c0, c1),
        }
        for ten, doan in good.items():
            check(ten, not vp(doan))
    except Exception as e:
        check("ratchet: lay duoc helper cua test_bai57 (%s)" % e, False)

print("DAT — 0 loi" if fails == 0 else "CO LOI — %d loi" % fails, "(%d ca)" % total)
sys.exit(1 if fails else 0)
