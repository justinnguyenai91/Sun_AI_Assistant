# -*- coding: utf-8 -*-
"""KHOAN-E312-B-HOISAU-SUA-V1 (GS E554): args.chi_so is the only source for the
metric in hoi_sau_service.chay. Present ('loi' / 'dung') -> runs as before;
missing / invalid -> asks back with the fixed hs_tham_so reply
(HoiSauTraLoi, catalog text vi/en/ko), and the reply does not change when
raw_query changes (invariance). Other bad params keep the old road
(HoiSauVeDuongCu). Warehouse / MES are stubbed; no LLM / MES / warehouse.

Run:  python tests/test_e312_hoisau_missing_chiso.py   (from Backend).
"""
import io
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from _khai_auth import chay_khai  # noqa: E402
from app.adapters import data_notes as dn, dw_reader, hoi_sau_service as hss  # noqa: E402
from app.adapters.supply_service import get_supply_service  # noqa: E402

# Catalog text of hs_tham_so, copied by hand from khung_tra_loi.py:1660.
EXPECTED = {
    "vi": "Câu hỏi nguyên nhân thiếu chỉ số, line hoặc kỳ hợp lệ nên chưa phân tích trên kho.",
    "en": "The root-cause question lacks a valid metric, line or period.",
    "ko": "\uc6d0\uc778 \uc9c8\ubb38\uc5d0 \uc720\ud6a8\ud55c \uc9c0\ud45c, line \ub610\ub294 \uae30\uac04\uc774 \uc5c6\uc5b4 \ucc3d\uace0\uc5d0\uc11c \ubd84\uc11d\ud558\uc9c0 \uc54a\uc558\uc2b5\ub2c8\ub2e4.",
}

fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "" if got is None else "-> %r" % (got,))


DW_CALLS = []


async def _tok(self, f, t, m):
    return True


async def _snap(code):
    return date(2026, 9, 20)


async def _hoi(code, cs, line, model, d0, d1):
    DW_CALLS.append(cs)
    lich = {"so_ngay": 7, "ngay_co_lich": 5, "ngay_khong_lich": [], "phut_tb_ngay_co_lich": 480,
            "tang_ca_tb_ngay": 0, "cac_ca": ["1"], "ngay_co_nguoi_truc": 5,
            "nguoi_truc_tb_ngay_co_truc": 3, "do_phu_nguoi_truc": 1.0, "san_luong": 500}
    return {"chi_so": cs, "line_code": line, "model_code": model,
            "nghi_pham": [{"loai": "symptom", "ma": "S1", "chenh_lech": 1.5, "ty_le_ky": 0.2,
                           "ty_le_nen": 0.1, "he_so": 2.0, "so_ky": 5, "so_nen": 3,
                           "du_mau": True, "bang_chung": {"walk": []}}],
            "nghi_pham_linh_kien": [], "lich_nhan_luc": {"ky": lich, "nen": lich},
            "ky": [d0, d1], "nen": [d0, d1], "ghi_chu_cau": []}


async def _dwchk(self, plan_, routing, thang, read, period):
    code = "DW1"
    rng = await period(code, thang)
    return code, rng, await read(code, thang)


def _plan(locale="vi", raw="", **flt):
    f = {"factoryCode": "TMS", "lineCode": "FC01", "from": "2026-09-01", "to": "2026-09-07"}
    f.update(flt)
    f = {k: v for k, v in f.items() if v is not None}  # None drops the key: absent chiSo
    return {"filters": f, "locale": locale, "raw_query": raw}


def _run(plan):
    DW_CALLS.clear()
    dn.begin()
    try:
        return ("ok", chay_khai(hss.chay(plan), token="tok-e312"))
    except hss.HoiSauTraLoi as e:
        return ("traloi", e)
    except hss.HoiSauVeDuongCu as e:
        return ("veduongcu", e)
    except Exception as e:  # noqa: BLE001
        return ("other:" + type(e).__name__, e)


_SAVED = (dw_reader.enabled, dw_reader.snapshot_date, dw_reader.hoi_sau)
_SVC = get_supply_service()
_SAVED_SVC = (type(_SVC)._token_ok, type(_SVC)._dw_checked)
try:
    dw_reader.enabled = lambda: True
    dw_reader.snapshot_date = _snap
    dw_reader.hoi_sau = _hoi
    type(_SVC)._token_ok = _tok
    type(_SVC)._dw_checked = _dwchk

    # Present metric runs as before; the raw text never overrides args.
    for loc in ("vi", "en", "ko"):
        for cs, raw in (("loi", "vi sao loi"), ("dung", "dung may"), ("loi", "dung may")):
            kind, out = _run(_plan(loc, raw, chiSo=cs))
            sec = "nghi_pham_loi" if cs == "loi" else "nghi_pham_dung"
            check("present %s %s raw %r runs, warehouse got %s" % (loc, cs, raw, cs),
                  kind == "ok" and DW_CALLS == [cs]
                  and any(r.get("section") == sec for r in out), (kind, DW_CALLS))

    # Missing / invalid metric asks back; same ticket, raw_query varies -> same reply.
    for loc in ("vi", "en", "ko"):
        seen = set()
        for cs in (None, "", "oee"):
            for raw in ("loi", "dung may", ""):
                kind, out = _run(_plan(loc, raw, chiSo=cs))
                ok = (kind == "traloi" and out.ly_do == "tham_so"
                      and out.cau(loc) == EXPECTED[loc] and DW_CALLS == [])
                check("missing chiSo=%r raw=%r %s asks back hs_tham_so" % (cs, raw, loc),
                      ok, (kind, getattr(out, "ly_do", None), DW_CALLS))
                seen.add((kind, getattr(out, "ly_do", None),
                          out.cau(loc) if kind == "traloi" else None))
        check("invariant %s: raw_query varies -> same ask-back" % loc, len(seen) == 1, seen)

    # Other bad params keep the old road (fixed reply is only for the metric).
    for tag, flt in (("line blank", {"chiSo": "loi", "lineCode": "   "}),
                    ("from>to", {"chiSo": "loi", "from": "2026-09-07", "to": "2026-09-01"}),
                    ("model NUL", {"chiSo": "loi", "modelCode": "A\x00B"})):
        kind, out = _run(_plan("vi", "vi sao loi", **flt))
        check("other bad param %s still VeDuongCu tham_so" % tag,
              kind == "veduongcu" and out.ly_do == "tham_so", kind)

    # The raw-question re-read is gone from the product code.
    _src = open(os.path.join(os.path.dirname(__file__), "..", "app", "adapters",
                             "hoi_sau_service.py"), encoding="utf-8").read()
    check("product code no longer reads raw_query", "raw_query" not in _src)
    check("product code no longer calls hoi_sau_plan", "hoi_sau_plan" not in _src)
finally:
    dw_reader.enabled, dw_reader.snapshot_date, dw_reader.hoi_sau = _SAVED
    type(_SVC)._token_ok, type(_SVC)._dw_checked = _SAVED_SVC

print("%s — %d loi / %d ca" % ("DAT" if not fails else "CO LOI", fails, total))
sys.exit(1 if fails else 0)
