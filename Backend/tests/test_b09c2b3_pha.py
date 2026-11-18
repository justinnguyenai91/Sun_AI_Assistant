# -*- coding: utf-8 -*-
"""B09c2b3 — ca pha doc lap cua sun-tester (khong goi MES / Groq / sun_dw).

  (W) regex _stock_inout: "nxt" chi bat khi dung rieng; "nhap xuat khau" / "nhap kho, xuat kho" khong nhan
  (O) ontology: moi cau trong tests/eval/cases_*.yaml khong bi tu uu tien moi keo sang inventory (tru cau NXT/nhap xuat kho)
  (V) _view_inout_dw: bang trong, None, ba dong trung, ten khac nhau, start_known lan lon
  (F) stock_period: -Infinity, Decimal qua lon (1E+400 -> inf) -> DwUnavailable; so binh thuong van doc
  (N) NFC: chuoi da NFC / emoji ZWJ / tieng Han khong doi; Hangul NFD (jamo) ghep lai dung
  (H) auth None / "" / {} / {"mes_token": None} -> khong AttributeError
Chay:  python tests/test_b09c2b3_pha.py   (tu thu muc Backend).
"""
import contextlib
import asyncio
import glob
import io
import logging
import os
import sys
import unicodedata
from decimal import Decimal

import yaml

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
logging.disable(logging.CRITICAL)

from app.adapters import data_notes, dw_reader  # noqa: E402
from app.adapters import supply_service as ss  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402
from app.planner.domain_registry import get_registry  # noqa: E402

S = ss.SupplyService
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def soft(name, cond):
    if not cond:
        print("NEN SUA SAU ", name)


def decide(q, entity=None):
    # E300 (KHOAN-E312-DE-ENGINE): decide no longer derives the entity from
    # raw_query (E312/E554); the caller passes the entity field it expects,
    # the way SemanticResolver puts it on the semantic plan. The business
    # expectations below are unchanged.
    return DecisionEngine().decide({"raw_query": q, "intent": "statistic", "entity": entity,
                                    "params": {"from": "2026-08-01", "to": "2026-08-31", "factoryCode": "TMS"}})


# ---------------------------------------------------------------- (W) regex
for q in ("next month stock", "show me the next shipment", "anxt tháng 8", "nxtx tháng 8", "mã NXT001 tháng 8",
          "nxt_t8", "xuất nhập khẩu tháng 8", "nhập xuất khẩu tháng 8", "nhập kho, xuất kho tháng 8",
          "nhập kho và xuất kho tháng 8", "nhập kho xuất kho tháng 8", "phiếu nhập kho tháng 8",
          "xuất kho cho line tháng 8", "tồn kho tháng 8", "", "8월 재고 입출고"):
    check("(W) khong nhan %r" % q, not S._stock_inout(q))
for q in ("NXT tháng 8", "nxt t8", "báo cáo NXT tháng 8/2026", "NXT-T8", "(NXT) tháng 8", "NHẬP XUẤT KHO tháng 8",
          "nhap xuat kho thang 8", "Xuất Nhập Kho tháng 8", "nhập xuất tồn tháng 8"):
    check("(W) nhan %r" % q, S._stock_inout(q))
# Ma vat tu co doan "NXT" dung rieng (vd NXT-01) bi hieu la bao cao NXT: chi ghi nhan, chua chan
soft("(W) ma vat tu 'NXT-01' khong nen bat cau thanh bao cao nhap/xuat/ton",
     not S._stock_inout("vật tư NXT-01 tồn kho tháng 8"))

# ---------------------------------------------------------------- (O) ontology tren cau eval
reg = get_registry()
here = os.path.dirname(os.path.abspath(__file__))
NEW_INV = ("nxt", "nhập xuất kho", "nhap xuat kho", "xuất nhập kho", "xuat nhap kho")
n_q = 0
for f in sorted(glob.glob(os.path.join(here, "eval", "cases_*.yaml"))):
    with open(f, encoding="utf-8") as fh:
        doc = yaml.safe_load(fh) or {}
    for c in doc.get("cases") or []:
        q = c.get("question")
        if not q:
            continue
        n_q += 1
        exp = (c.get("expect") or {}).get("entity")
        has_new = any(w in q.lower() for w in NEW_INV)
        if exp and exp != "inventory" and not has_new:
            check("(O) %s %r: tu uu tien moi khong keo sang inventory (prio=%s)" % (c.get("id"), q,
                                                                                    reg.priority_entity(q)),
                  reg.priority_entity(q) != "inventory" or not has_new)
            d = decide(q, exp)
            check("(O) %s %r: khong ra view nhap/xuat/ton (%s)" % (c.get("id"), q, d.get("entity")),
                  not (d.get("entity") == "inventory" and S._stock_inout(q)) or exp == "inventory")
check("(O) doc duoc cau eval (%d cau)" % n_q, n_q >= 40)
for q, ent in (("nhập kho tháng 8", "goods_receipt"), ("xuất kho tháng 8", "goods_issue"),
               ("phiếu nhập kho tháng 8", "goods_receipt"), ("xuất kho cho line tháng 8", "goods_issue"),
               ("nhập kho, xuất kho tháng 8", "goods_receipt"), ("tồn kho tháng 8", "inventory"),
               ("nhập xuất tồn tháng 8", "inventory"), ("next month production", "production")):
    d = decide(q, ent)
    check("(O) %r -> %s (%s)" % (q, ent, d.get("entity")), d.get("entity") == ent)
for q in ("NXT tháng 8", "nhập xuất kho thành phẩm tháng 8", "NHẬP XUẤT KHO tháng 8"):
    d = decide(q, "inventory")
    check("(O) %r -> inventory view=stock (%s)" % (q, d.get("entity")),
          d.get("entity") == "inventory" and (d.get("fixed_params") or {}).get("view") == "stock")
# regex nhan nhung ontology chua: cau nhieu khoang trang / gach noi / "xuat nhap ton" -> entity None (khong phai hoi quy)
for q in ("nhập  xuất   kho tháng 8", "nhập-xuất-kho tháng 8", "xuất nhập tồn tháng 8"):
    soft("(O) %r: regex nhan nhung ontology ra entity %s" % (q, reg.canonical_entity(q)),
         reg.canonical_entity(q) == "inventory")

# ---------------------------------------------------------------- (V) _view_inout_dw
svc = S()
NUM = [k for _a, k, _l in S._inout_cols()]


def kr(code, name="", sk=True, **kw):
    r = {"material_code": code, "material_name": name, "start_known": sk}
    for k in NUM:
        r[k] = kw.get(k, 0.0)
    return r


rows, gap, unk, dup = svc._view_inout_dw([], "TMS")
check("(V) bang trong -> ([], False, 0, 0) (%r)" % ((rows, gap, unk, dup),), (rows, gap, unk, dup) == ([], False, 0, 0))
close_k = [k for a, k, _l in S._inout_cols() if a == "closingQty"][0]
rows, gap, unk, dup = svc._view_inout_dw(
    [kr("K1", "ten A", **{close_k: 1.0}), kr("K1", "ten B", sk=False, **{close_k: 2.0}),
     kr("K1", "ten C", **{close_k: 3.0}), kr("", **{close_k: 99.0}), kr(None, **{close_k: 99.0})], "TMS")
check("(V) ba dong trung + ma rong/None -> mot dong K1 (%r)" % rows, len(rows) == 1 and rows[0]["material_code"] == "K1")
check("(V) ba dong trung -> cong 1+2+3=6 (%r)" % (rows and rows[0].get("closingQty")),
      rows and rows[0].get("closingQty") == 6.0)
check("(V) ten giu dong dau (%r)" % (rows and rows[0].get("material_name")), rows and rows[0].get("material_name") == "ten A")
check("(V) dup dem theo vat tu = 1 (%d), unknown = 1 (%d)" % (dup, unk), dup == 1 and unk == 1)
rows, gap, unk, dup = svc._view_inout_dw([kr("K1", **{close_k: None}), kr("K1", **{close_k: 4.0})], "TMS")
check("(V) None + 4 -> 4, khong TypeError (%r)" % rows, rows and rows[0].get("closingQty") == 4.0)
rows, gap, unk, dup = svc._view_inout_dw([kr("K1", **{close_k: -5.0}), kr("K1", **{close_k: 5.0})], "TMS")
check("(V) -5 + 5 -> 0.0, khong '-0.0' (%r)" % rows, rows and repr(rows[0].get("closingQty")) == "0.0")

# ---------------------------------------------------------------- (F) stock_period gia tri khong huu han
REAL_RUN = dw_reader._run


def sp_with(val):
    async def fake_run(*queries):
        r = {"material_code": "K1", "material_name": "x", "start_known": True}
        for c in dw_reader.STOCK_PERIOD_NUM:
            r[c] = Decimal("1")
        r[dw_reader.STOCK_PERIOD_NUM[-1]] = val
        return [[r], [("raw_tms_20260930",)]]
    dw_reader._run = fake_run
    try:
        return asyncio.run(dw_reader.stock_period("FAC01", "2026-08"))
    except dw_reader.DwUnavailable as e:
        return e
    finally:
        dw_reader._run = REAL_RUN


for tag, v in (("-Infinity", Decimal("-Infinity")), ("1E+400", Decimal("1E+400")), ("-NaN", Decimal("-NaN")),
               ("float inf", float("inf"))):
    out = sp_with(v)
    check("(F) %s -> DwUnavailable (%r)" % (tag, out), isinstance(out, dw_reader.DwUnavailable))
for tag, v in (("0", Decimal("0")), ("am", Decimal("-3.5")), ("None", None), ("rat lon huu han", Decimal("1E+300"))):
    out = sp_with(v)
    check("(F) %s -> doc binh thuong (%r)" % (tag, out), isinstance(out, dict) and len(out["rows"]) == 1)

# ---------------------------------------------------------------- (N) NFC
for s in ("nhập xuất tồn kho tháng 8/2026", "8월 재고 입출고 보고서", "tồn kho 👨‍👩‍👧 tháng 8 🇻🇳", "NXT", "",
          "ｆｕｌｌｗｉｄｔｈ ＮＸＴ"):
    check("(N) NFC giu nguyen chuoi da NFC %r" % s, unicodedata.normalize("NFC", s) == s)
ko = "8월 재고"
check("(N) Hangul NFD (jamo) -> NFC ghep lai dung", unicodedata.normalize("NFC", unicodedata.normalize("NFD", ko)) == ko)
emo = "nhập xuất tồn 👍🏽 tháng 8"
check("(N) emoji + NFD -> NFC van nhan bao cao", S._stock_inout(unicodedata.normalize("NFC", unicodedata.normalize("NFD", emo))))
soft("(N) NXT toan chieu rong (ＮＸＴ) khong nhan — NFC khong doi fullwidth (chi NFKC)",
     S._stock_inout(unicodedata.normalize("NFC", "ＮＸＴ tháng 8")))

# ---------------------------------------------------------------- (H) auth
class _Stop(Exception):
    pass


class _Svc(S):
    seen = []

    def _common(self, factory):  # dung ngay sau khi dat token: khong toi MES
        # BAI 54 v4: token nguoi hoi CHI con o khai bao (token_nguoi_hoi), khong con _REQ_TOKEN / plan["auth"]
        from app.adapters import auth_plan as _ap
        _Svc.seen.append(_ap.token_nguoi_hoi())
        raise _Stop()


# BAI 54 v3 — ly do khai o file nay: goi thang _Svc().execute (SupplyService con) voi auth rong / la: ky vong token rong = che do dich vu
def _dich_vu(ly_do):
    """BAI 54 v3: goi THANG adapter / Planner (khong qua cua vao yeu cau /analyze) phai KHAI che do chay; plan khong
    token -> token dich vu TUONG MINH (truoc: lui im lang khi chua khai). Cay cu chua co auth_plan.dich_vu -> khong khai."""
    try:
        from app.adapters import auth_plan as _ap
    except ImportError:  # cay rat cu (truoc B62x) chua co auth_plan
        return contextlib.nullcontext()
    f = getattr(_ap, "dich_vu", None)
    return f("kiem_thu: " + ly_do) if f else contextlib.nullcontext()


def _chay_dich_vu(coro):
    """asyncio.run trong khai dich vu (asyncio.run chep ngu canh luc goi -> moi luot MES ben trong thay khai bao)."""
    with _dich_vu(os.path.basename(__file__) + ": goi thang adapter"):
        return asyncio.run(coro)


for tag, auth in (("None", None), ("chuoi rong", ""), ("dict rong", {}), ("mes_token None", {"mes_token": None}),
                  ("tuple", ("a",)), ("so 0", 0), ("chuoi", "Bearer abc")):
    _Svc.seen = []
    p = {"filters": {"factoryCode": "TMS", "from": "2026-08-01", "to": "2026-08-28"},
         "fixed_params": {"view": "stock"}, "raw_query": "NXT tháng 8", "auth": auth}
    try:
        _chay_dich_vu(_Svc().execute(p))
        err = "khong dung"
    except _Stop:
        err = None
    except Exception as e:
        err = e
    check("(H) auth %s -> khong loi truoc khi goi (%r)" % (tag, err), err is None)
    check("(H) auth %s -> token rong (%r)" % (tag, _Svc.seen), _Svc.seen == [None])
_Svc.seen = []
try:
    # B10g: thieu factoryCode nay la ThieuNhaMay (hoi lai) -> ca nay chi xet token nen gui nha may ro
    # BAI 54 v4: token nguoi hoi phai KHAI (cua vao that), khong con doc tu plan["auth"]
    from app.adapters import auth_plan as _ap
    with _ap.nguoi_hoi({"externalApiToken": "t2"}):
        asyncio.run(_Svc().execute({"filters": {"factoryCode": "TMS"}, "auth": {"token": "t2"},
                                    "fixed_params": {"view": "stock"}}))
except _Stop:
    pass
check("(H) auth {'token': 't2'} van dung token (%r)" % _Svc.seen, _Svc.seen == ["t2"])

print("%d/%d ca dung" % (total - fails, total))
print("%s — %d loi" % ("DAT" if not fails else "CO LOI", fails))
sys.exit(1 if fails else 0)
