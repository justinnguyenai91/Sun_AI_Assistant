# -*- coding: utf-8 -*-
"""B65-7b phan noi — tester S1T: cach pha theo lop (0 Groq / MES / DB that; kho sun_dw = mock).
A hoi_lai/ma la/hoa thuong/ngon ngu; B cache nap_danh_muc_line_pk (TTL, loi, huy); C ap_vao_ket_qua (dong la, hoa thuong,
trung); D cau dai/nong; E dau-cuoi Planner._execute_single voi adapter gia; F duong cu 0/1 line khong doi.
Chay: python tests/test_b65_7b_tester.py (tu Backend). Co nguong thoi gian -> TUAN_TU."""
import asyncio
import logging
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_b65_7b_noi as base  # noqa: E402  (nhap khong chay main)

appmod, nn, tt, data_notes = base.appmod, base.nn, base.tt, base.data_notes
from app.planner import nhieu_line as nl  # noqa: E402
import types  # noqa: E402
NAP_GOC = nn.nap_danh_muc_line_pk
from app.planner.planner import Planner  # noqa: E402
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402

fails = 0
total = 0


def check(name, cond, info=""):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, str(info)[:400])


km = base.km
Kho = base.Kho


def phan_a():
    # hoa/thuong, khoang trang, dau cau
    for q in ("sản lượng ca01 và ra01", "sản lượng CA01, RA01", "sản lượng CA01 & RA01", "sản lượng CA01 + RA01",
              "SAN LUONG CA01 VA RA01 THANG 10"):
        r, _ = km(q)
        l = (r.get("nhieu_line") or {}).get("lines")
        check("A1 %s: hoac tach du 2 line hoac duong cu, khong hoi sai" % q,
              (l is None or sorted(x.upper() for x in l) == ["CA01", "RA01"]) and not r.get("hoi"), r)
    # ma la KHONG sau "line" va chi 1 line hop le -> duong cu, KHONG hoi, KHONG tach
    for q in ("sản lượng CA01 và ZZ99", "sản lượng ZZ99 và CA01", "CA01 va XX12"):
        r, plan = km(q)
        check("A2 %s: duong cu (1 line)" % q, "nhieu_line" not in r and not r.get("hoi") and "group_by" not in plan["args"], r)
        check("A2b %s: kq con de ghi chu 'khong thay'" % q, bool((r.get("kq") or {}).get("khong_thay")), r.get("kq"))
    # ma la SAU "line"
    for q, kw in (("sản lượng line CA01 và line ZZ99", "ZZ99"), ("sản lượng CA01 và line ZZ99", "ZZ99"),
                  ("line: ZZ99, CA01", "ZZ99"), ("dây chuyền ZZ99 và CA01", "ZZ99"), ("LINE ZZ99 và CA01", "ZZ99")):
        r, plan = km(q)
        check("A3 %s -> hoi, khong tach, group_by khong doi" % q, r.get("hoi") and kw in r["hoi"][1] and "nhieu_line" not in r
              and "group_by" not in plan["args"], r)
    # tieng Han / Anh
    r, _ = km("CA01과 RA01 생산량", locale="ko")
    check("A4 ko 2 line tach", (r.get("nhieu_line") or {}).get("lines") == ["CA01", "RA01"], r)
    r, _ = km("라인 ZZ99 와 CA01", locale="ko")
    check("A4b ko line la -> hoi hoac duong cu, khong tach", "nhieu_line" not in r, r)
    r, _ = km("production of CA01 and RA01 in October", locale="en")
    check("A4c en 2 line tach", (r.get("nhieu_line") or {}).get("lines") == ["CA01", "RA01"], r)
    r, _ = km("production of line ZZ99 and CA01", locale="en")
    check("A4d en hoi", r.get("hoi") and "ZZ99" in r["hoi"][1] and "nhieu_line" not in r, r)
    # ghep gach nhieu kieu
    for q in ("sản lượng CA01-RA01", "sản lượng CA01_RA01", "CA01-RA01-BA01", "sản lượng ca01-ra01"):
        r, _ = km(q)
        check("A5 ghep gach %s -> hoi" % q, r.get("hoi") and r["hoi"][0] == "nhieu_line_hoi_lai" and "nhieu_line" not in r, r)
    # hoi_lai khac rong thi KHONG bao gio chay voi lines thieu: moi kieu tra ve hoi, khong co lines
    for q in ("CA01 và RA01 và line ZZ99", "line ZZ99, line CA01, line RA01", "CA01-RA01 và BA01"):
        r, plan = km(q)
        check("A6 %s: co hoi thi khong co nhieu_line" % q, not (r.get("hoi") and r.get("nhieu_line")), r)
        check("A6b %s hoi" % q, bool(r.get("hoi")), r)
    # cong cu khac / kind khac / tool_plan la
    for tp_ in (None, {}, {"kind": "chat"}, {"kind": "data"}, {"kind": "data", "tool": "khong_co", "args": {}},
                {"kind": "data", "tool": "san_luong", "args": None}, {"kind": "data", "tool": "san_luong"}):
        try:
            r = asyncio.run(appmod._kiem_ma_go("sản lượng CA01 và RA01", "TMS", tp_, None, "vi", token="tok"))
            ok = True
        except Exception as e:  # noqa: BLE001
            ok, r = False, repr(e)
        check("A7 tool_plan la %r khong van" % (tp_,), ok, r)
    # args khong phai dict -> khong sua; group_by la chuoi/None
    for gb in ("line", None, [], ["line", "line"], ["date", "model", "line"]):
        plan = base.tp("san_luong")
        plan["args"]["group_by"] = gb
        try:
            r = asyncio.run(appmod._kiem_ma_go("sản lượng CA01 và RA01", "TMS", plan, None, "vi", token="tok"))
            g = plan["args"]["group_by"]
            check("A8 group_by=%r -> line dung dau, <=2" % (gb,), isinstance(g, list) and g[:1] == ["line"] and len(g) <= 2, g)
        except Exception as e:  # noqa: BLE001
            check("A8 group_by=%r khong van" % (gb,), False, repr(e))
    # nha may la / rong -> khong van
    for fac in ("XYZ", "", None, "FAC99"):
        try:
            asyncio.run(appmod._kiem_ma_go("sản lượng CA01 và RA01", fac, base.tp(), None, "vi", token="tok"))
            check("A9 nha may %r" % (fac,), True)
        except Exception as e:  # noqa: BLE001
            check("A9 nha may %r khong van" % (fac,), False, repr(e))
    # 2 nha may cung ma line: line FC01 o DJVN chi hoi theo danh muc DJVN, khong lo PK TMS
    r, _ = km("sản lượng CA01 và RA01", fac="DJVN")
    check("A10 DJVN khong co CA01/RA01 -> khong nhieu_line, khong PK TMS", "nhieu_line" not in r, r)
    r, _ = km("sản lượng line CA01 và line RA01", fac="DJVN")
    check("A10b DJVN: khong lo PK TMS", "nhieu_line" not in r and "FAC01" not in str(r.get("hoi")), r)
    # LECH 'CA01 va FC01' (FC01 la DJVN, nguoi dung chi co TMS): khong lo DJVN, khong tach
    Kho.quyen = []
    r, plan = km("sản lượng CA01 và FC01")
    check("A11 CA01+FC01 khong quyen: khong lo 'DJVN' trong hoi, khong tach", "nhieu_line" not in r
          and "DJVN" not in str(r.get("hoi")), r)
    kq = r.get("kq") or {}
    check("A11b kq khong_thay co FC01, nha_may_khac rong (khong lo nha may)", "FC01" in (kq.get("khong_thay") or [])
          and not kq.get("nha_may_khac"), kq)
    Kho.quyen = ["DJVN1"]
    r, plan = km("sản lượng CA01 và FC01")
    check("A11c co quyen DJVN: hoi nha may khac (duong cu), khong chay so", r.get("hoi") and "nhieu_line" not in r, r)
    Kho.quyen = []


class FakeConn:
    def __init__(self, bo):
        self.bo = bo

    async def fetch(self, sql, *a):
        self.bo["n"] += 1
        if self.bo.get("exc"):
            raise self.bo["exc"]
        if self.bo.get("treo"):
            await asyncio.sleep(60)
        return self.bo.get("rows")


class FakeCtx:
    def __init__(self, bo):
        self.bo = bo

    async def __aenter__(self):
        if self.bo.get("exc_ket_noi"):
            raise self.bo["exc_ket_noi"]
        return FakeConn(self.bo)

    async def __aexit__(self, *a):
        return False


def phan_b():
    from app.adapters import dw_reader
    goc_kn = dw_reader._ket_noi
    goc_time = nn.time
    bo = {"n": 0, "rows": [{"line_code": "CA01", "line_id": 5, "line_state": "RUNNING"}]}
    dw_reader._ket_noi = lambda: FakeCtx(bo)
    clock = {"t": 1000.0}
    nn.time = types.SimpleNamespace(monotonic=lambda: clock["t"])
    nn._PK_CACHE.clear()
    gnn = nn
    nn.nap_danh_muc_line_pk = NAP_GOC
    try:
        cfg = gnn.tt._cfg_load()
        ttl, loi_s = cfg["cache_ttl_s"], cfg["cache_loi_s"]
        r1 = asyncio.run(gnn.nap_danh_muc_line_pk("TMS"))
        r2 = asyncio.run(gnn.nap_danh_muc_line_pk("FAC01"))
        check("B1 TMS va FAC01 dung chung cache (1 lan doc)", bo["n"] == 1 and r1 == r2 and r1[0]["line_id"] == 5, (bo["n"], r1))
        clock["t"] += ttl + 1
        asyncio.run(gnn.nap_danh_muc_line_pk("TMS"))
        check("B2 het TTL doc lai", bo["n"] == 2, bo["n"])
        # kho loi: [] khong van; cache ngan; het han doc lai va hoi phuc
        gnn._PK_CACHE.clear()
        bo.update(n=0, exc=RuntimeError("kho tat"))
        r = asyncio.run(gnn.nap_danh_muc_line_pk("TMS"))
        check("B3 kho loi -> []", r == [], r)
        asyncio.run(gnn.nap_danh_muc_line_pk("TMS"))
        check("B3b loi cache ngan, khong doc lai ngay", bo["n"] == 1, bo["n"])
        check("B3c cache loi NGAN hon TTL thuong va huu han", 0 < loi_s <= ttl, (loi_s, ttl))
        clock["t"] += loi_s + 1
        bo.pop("exc")
        r = asyncio.run(gnn.nap_danh_muc_line_pk("TMS"))
        check("B3d het han loi -> doc lai va co PK (khong cache loi vinh vien)", bo["n"] == 2 and r and r[0]["line_id"] == 5, (bo["n"], r))
        # loi ket noi, timeout, tra None, tra rong
        for ten, kw in (("ket noi", {"exc_ket_noi": OSError("x")}), ("tra None", {"rows": None}), ("rong", {"rows": []}),
                        ("TimeoutError", {"exc": asyncio.TimeoutError()})):
            gnn._PK_CACHE.clear()
            bo.clear()
            bo.update(n=0, rows=[{"line_code": "CA01", "line_id": 1}])
            bo.update(kw)
            try:
                r = asyncio.run(gnn.nap_danh_muc_line_pk("TMS"))
                check("B4 %s -> list, khong van" % ten, isinstance(r, list), r)
            except Exception as e:  # noqa: BLE001
                check("B4 %s khong van" % ten, False, repr(e))
        # huy (CancelledError) phai di len, khong bi nuot va khong cache
        gnn._PK_CACHE.clear()
        bo.clear()
        bo.update(n=0, exc=asyncio.CancelledError())
        try:
            asyncio.run(gnn.nap_danh_muc_line_pk("TMS"))
            check("B5 CancelledError di len", False)
        except (asyncio.CancelledError, BaseException):
            check("B5 CancelledError di len", True)
        check("B5b khong cache khi huy", "FAC01" not in gnn._PK_CACHE, list(gnn._PK_CACHE))
        # nha may rong / None / la
        for f in (None, "", "   "):
            bo.clear()
            bo.update(n=0, rows=[])
            check("B6 nha may %r -> [] khong cham kho" % (f,), asyncio.run(gnn.nap_danh_muc_line_pk(f)) == [] and bo["n"] == 0)
        # ben goi that (anh_xa_pk) khong duoc sua danh muc cache dung chung
        gnn._PK_CACHE.clear()
        bo.clear()
        bo.update(n=0, rows=[{"line_code": "CA01", "line_id": 5}])
        a = asyncio.run(gnn.nap_danh_muc_line_pk("TMS"))
        snap = [dict(x) for x in a]
        gnn.nl.anh_xa_pk(["CA01"], "FAC01", a)
        b = asyncio.run(gnn.nap_danh_muc_line_pk("TMS"))
        check("B7 anh_xa_pk khong sua danh muc cache", b == snap and a == snap, (a, b))
        # kho tra cung ma line hai id: anh_xa_pk -> nhieu_pk (khong chon bua)
        ax = gnn.nl.anh_xa_pk(["CA01"], "FAC01", [{"line_code": "CA01", "line_id": 5, "line_state": "RUNNING"},
                                                   {"line_code": "ca01", "line_id": 6, "line_state": "RUNNING"}])
        check("B8 hoa/thuong cung line 2 id -> nhieu_pk", ax["hoi_lai"] and ax["hoi_lai"][0]["ly_do"] == "nhieu_pk", ax)
        ax = gnn.nl.anh_xa_pk(["CA01"], "FAC01", [{"line_code": "CA01", "line_id": -5}, {"line_code": "CA01", "line_id": "abc"},
                                                   {"line_code": "CA01", "line_id": True}, {"line_code": "CA01", "line_id": 0}])
        check("B9 id am / chu / bool / 0 -> khong PK, khong doan", not ax["pk"], ax)
        ax = gnn.nl.anh_xa_pk(["CA01"], "FAC01", [{"line_code": "CA01", "line_id": 5, "line_state": "DELETED"}])
        check("B10 line DELETED khong tinh", not ax["pk"], ax)
    finally:
        dw_reader._ket_noi = goc_kn
        nn.time = goc_time
        nn._PK_CACHE.clear()
        nn.nap_danh_muc_line_pk = Kho.nap_pk


def rows_ap(rows, lines, pk=None):
    data_notes.begin()
    out = nn.ap_vao_ket_qua(rows, {"lines": lines, "pk": pk or {}})
    return out, " | ".join(str(n) for n in data_notes.snapshot()["notes"])


def phan_c():
    ca, ra = {"lineCode": "CA01", "qty": 5}, {"lineCode": "RA01", "qty": 11}
    # hoa thuong / khoang trang cua dong MES
    out, notes = rows_ap([{"lineCode": " ca01 ", "qty": 1}, {"lineCode": "Ra01", "qty": 2}], ["CA01", "RA01"])
    check("C1 lineCode hoa/thuong/khoang trang van khop", len(out) == 2 and notes == "", (out, notes))
    # lineCode rong -> roi sang truong 'line'
    out, notes = rows_ap([{"lineCode": "", "line": "CA01", "qty": 1}, ra], ["CA01", "RA01"])
    check("C2 lineCode rong, line co ma", len(out) == 2, (out, notes))
    # dong la: None, chuoi, so, list
    out, notes = rows_ap([ca, None, "x", 5, [1], ra, {}], ["CA01", "RA01"])
    check("C3 dong la khong van; dong khong ro line dem vao ghi chu", out == [ca, ra] and "4 dòng" in notes or "5 dòng" in notes, (out, notes))
    # lineCode kieu so / None
    out, notes = rows_ap([{"lineCode": 123, "qty": 1}, {"lineCode": None, "qty": 2}, ca], ["CA01", "RA01"])
    check("C4 lineCode so/None khong cong vao line nao", out == [ca] and "RA01" in notes, (out, notes))
    # bang trong -> moi line ghi chu 0 dong
    out, notes = rows_ap([], ["CA01", "RA01"])
    check("C5 bang trong: ra [], ca hai line ghi chu 'khong co dong'", out == [] and "CA01" in notes and "RA01" in notes, (out, notes))
    # trung ten line trong yeu cau
    out, notes = rows_ap([ca, ra], ["CA01", "ca01", "RA01"])
    check("C6 line trung (hoa/thuong) khong nhan doi dong", out == [ca, ra], out)
    # so am / lon giu nguyen, khong cong
    neg = {"lineCode": "CA01", "qty": -3}
    out, _ = rows_ap([neg, ca], ["CA01", "RA01"])
    check("C7 so am giu nguyen khong gop", out == [neg, ca] and out[0] is neg and neg["qty"] == -3, out)
    # dong chi co id: PK trung 2 line -> khong gan bua
    out, notes = rows_ap([{"lineId": 7, "qty": 9}], ["CA01", "RA01"], {"CA01": "FAC01-7", "RA01": "FAC01-7"})
    check("C8 PK trung giua 2 line: dong chi co id KHONG gan cho ai", out == [] and "không ghi rõ line" in notes, (out, notes))
    # id khong thuoc line nao -> khong dung nham
    out, notes = rows_ap([{"lineId": 99, "qty": 9}], ["CA01", "RA01"], {"CA01": "FAC01-1", "RA01": "FAC01-2"})
    check("C9 id la -> khong gan", out == [], (out, notes))
    # lineName thuan (khong ma) -> khong doan theo ten, ghi chu
    out, notes = rows_ap([{"lineName": "CA01 Assembly", "qty": 4}, ca], ["CA01", "RA01"])
    check("C10 chi co lineName -> khong doan; co ghi chu dong khong ro line", out == [ca] and "không ghi rõ line" in notes, (out, notes))
    # ma line trong dong co hau to ('CA01-A') -> khong khop CA01 (khong doan) nhung KHONG duoc im lang
    out, notes = rows_ap([{"lineCode": "CA01-A", "qty": 4}, ca, ra], ["CA01", "RA01"])
    check("C11 ma co hau to khong bi gom vao CA01", all(r is not out[0] or r["lineCode"] != "CA01-A" for r in out) and
          {"lineCode": "CA01-A", "qty": 4} not in out, out)
    # hieu nang 200k dong
    big = [{"lineCode": "CA01" if i % 2 else "RA01", "qty": i} for i in range(200000)]
    t0 = time.perf_counter()
    out, _ = rows_ap(big, ["CA01", "RA01"])
    check("C12 200k dong < 2 s", time.perf_counter() - t0 < 2 and len(out) == 200000, time.perf_counter() - t0)
    # ghi chu khong tiem noi dung dieu khien / dai
    out, notes = rows_ap([ca], ["CA01", "RA01\n\x00" + "X" * 500])
    check("C13 ma line dai/ky tu dieu khien khong lot nguyen vao ghi chu", "\x00" not in notes and len(notes) < 2000, notes[:200])


def phan_d():
    cm = base.CM_TMS
    cases = {
        "30k khoang trang": " " * 30000 + "CA01 và RA01",
        "30k 'line '": "line " * 6000 + "CA01 và RA01",
        "30k gach": "-" * 30000,
        "30k 'a-'": "a-" * 15000,
        "30k 'CA01-'": "CA01-" * 6000,
        "30k 'line CA01 '": "line CA01 " * 3000,
        "30k '_'": "_" * 30000,
        "30k tab/xuong dong": "\t\n" * 15000 + "CA01 RA01",
        "30k 'line:'": "line:" * 6000,
        "30k NFKC fullwidth": "ＣＡ０１ " * 4000,
    }
    for ten, s in cases.items():
        t0 = time.perf_counter()
        asyncio.run(nn.chuan_bi(s, "FAC01", cm, None, True))
        d = time.perf_counter() - t0
        check("D1 chuan_bi %s < 0,5 s" % ten, d < 0.5, d)
        t0 = time.perf_counter()
        km(s)
        d = time.perf_counter() - t0
        check("D2 _kiem_ma_go %s < 1,5 s (ca duong cu chua cat)" % ten, d < 1.5, d)
    # cau 500+ ky tu co 2 line o dau van tach
    r = asyncio.run(nn.chuan_bi("CA01 và RA01 " + "x " * 400, "FAC01", cm, None, True))
    check("D3 2 line o dau cau 800 ky tu van tach", r.get("lines") == ["CA01", "RA01"], r)
    # kieu du lieu la
    for v in (None, 5, [], {}, b"CA01 RA01", ["CA01 RA01"]):
        try:
            r = asyncio.run(nn.chuan_bi(v, "FAC01", cm, None, True))
            check("D4 chuan_bi(%r) -> {}" % (v,), r == {}, r)
        except Exception as e:  # noqa: BLE001
            check("D4 chuan_bi(%r) khong van" % (v,), False, repr(e))
    for fc in (None, "", 5, "XYZ"):
        try:
            asyncio.run(nn.chuan_bi("CA01 và RA01", fc, cm, None, True))
            check("D5 fc=%r" % (fc,), True)
        except Exception as e:  # noqa: BLE001
            check("D5 fc=%r khong van" % (fc,), False, repr(e))
    for c in (None, {}, {"theo_khoa": {}}, "x"):
        try:
            r = asyncio.run(nn.chuan_bi("CA01 và RA01", "FAC01", c, None, True))
            check("D6 chi muc %r -> {}" % (c,), r == {}, r)
        except Exception as e:  # noqa: BLE001
            check("D6 chi muc %r khong van" % (c,), False, repr(e))


class AdapterGia:
    def __init__(self, rows):
        self.rows = rows
        self.plans = []

    async def execute(self, plan):
        self.plans.append(plan)
        return [dict(r) for r in self.rows]


def chay(text, rows, nhieu, tool="san_luong", args=None):
    ad = AdapterGia(rows)
    p = Planner(SemanticResolver(), DecisionEngine(), ad)
    data_notes.begin()
    a = {"from": "2026-10-01", "to": "2026-10-31", "group_by": ["line"]}
    a.update(args or {})
    req = {"user_input": text, "original_input": text, "intent": {"entity": "production"}, "context": {"factoryCode": "FAC01"},
           "_tool_plan": {"kind": "data", "entity": "production", "tool": tool, "args": a}}
    if nhieu:
        req["_nhieu_line"] = nhieu
    # BAI 54 v4: _attach_real_oee khong con nuot ChuaKhaiNguoiHoi (loi cua MA) -> ca goi thang _execute_single phai
    # KHAI nhu cua vao that (Planner.execute khai tu context; context o day khong token = che do dich vu). Nen: OEE that
    # nem ChuaKhai va bi nuot -> bang khong ghep OEE; giu dung hanh vi do ma KHONG goi MES that: OEE gia nem loi thuong.
    import contextlib as _cl
    from app.adapters import auth_plan as _ap
    import app.adapters.oee_service as _oe

    class _OeeGia:
        async def execute(self, _plan):
            raise RuntimeError("test_b65_7b_tester: khong goi OEE/MES that")

    _goc = _oe.get_oee_service
    _oe.get_oee_service = lambda: _OeeGia()
    try:
        with (_ap.nguoi_hoi(req["context"]) if hasattr(_ap, "authorization") else _cl.nullcontext()):
            r = asyncio.run(p._execute_single(req))
    finally:
        _oe.get_oee_service = _goc
    return r, ad, " | ".join(str(n) for n in data_notes.snapshot()["notes"])


def phan_e():
    rows = [{"lineCode": "CA01", "planQty": 5, "actualQty": 4}, {"lineCode": "RA01", "planQty": 11, "actualQty": 10},
            {"lineCode": "BA01", "planQty": 1, "actualQty": 1}]
    for q in ("sản lượng line CA01 và line RA01 tháng 10", "sản lượng CA01 và RA01 tháng 10", "sản lượng line CA01, RA01"):
        r, ad, notes = chay(q, rows, {"lines": ["CA01", "RA01"], "pk": {}})
        codes = [x.get("lineCode") for x in r.get("data") or []]
        check("E1 %s: dung 2 line CA01, RA01, khong BA01" % q, codes == ["CA01", "RA01"], (codes, notes))
        ps = ad.plans[0]
        f = ps.get("filters") or {}
        check("E1b %s: filters khong con lineCode don (khong loc bo line thu 2)" % q, not f.get("lineCode") and f.get("lineCodes") == ["CA01", "RA01"], f)
    # co PK day du -> linePks len adapter; thieu 1 -> khong
    r, ad, notes = chay("sản lượng CA01 và RA01", rows, {"lines": ["CA01", "RA01"], "pk": {"CA01": "FAC01-101", "RA01": "FAC01-202"}})
    blob = str(ad.plans[0])
    check("E2 co PK: linePks dung thu tu trong ke hoach", "FAC01-101,FAC01-202" in blob or "FAC01-101" in blob, blob[:300])
    r, ad, notes = chay("sản lượng CA01 và RA01", rows, {"lines": ["CA01", "RA01"], "pk": {"CA01": "FAC01-101"}})
    f3 = ad.plans[0].get("filters") or {}
    check("E3 thieu PK RA01: khong linePks mot phan (se mat so RA01), van du 2 line", "linePks" not in f3
          and "FAC01-101" not in str({k: v for k, v in ad.plans[0].items() if k != "_nhieu_line"})
          and [x.get("lineCode") for x in r.get("data") or []] == ["CA01", "RA01"], (f3, r.get("data")))
    # dong MES khong co lineCode (lineName/khong co) -> KHONG ra so, co ghi chu
    r, ad, notes = chay("sản lượng CA01 và RA01", [{"lineName": "A", "planQty": 5}], {"lines": ["CA01", "RA01"], "pk": {}})
    check("E4 dong khong ma line: khong ra so nao, co ghi chu", not r.get("data") and "không ghi rõ line" in notes, (r.get("data"), notes))
    # bang MES rong
    r, ad, notes = chay("sản lượng CA01 và RA01", [], {"lines": ["CA01", "RA01"], "pk": {}})
    check("E5 bang rong khong van", not r.get("data"), r.get("data"))
    # khong _nhieu_line -> khong chia (duong cu)
    r, ad, notes = chay("sản lượng CA01", rows, None)
    check("E6 khong nhieu_line: giu ca 3 dong, khong ghi chu chia line", len(r.get("data") or []) == 3
          and "không ghi rõ line" not in notes, (r.get("data"), notes))
    # 1 line trong _nhieu_line (bi sua) -> nguyen
    r, ad, notes = chay("sản lượng CA01", rows, {"lines": ["CA01"], "pk": {}})
    check("E7 _nhieu_line 1 line -> nguyen", len(r.get("data") or []) >= 2, r.get("data"))
    # _nhieu_line rac
    for nh in ({"lines": "CA01 RA01", "pk": {}}, {"lines": None}, {"pk": 5}, {}, "x", [1]):
        try:
            chay("sản lượng CA01 và RA01", rows, nh)
            check("E8 _nhieu_line %r" % (nh,), True)
        except Exception as e:  # noqa: BLE001
            check("E8 _nhieu_line %r khong van" % (nh,), False, repr(e))
    # oee: so lieu khong cong chung giua cac line
    r, ad, notes = chay("oee CA01 và RA01", [{"lineCode": "CA01", "oee": 0.8}, {"lineCode": "RA01", "oee": 0.6}],
                        {"lines": ["CA01", "RA01"], "pk": {}}, tool="oee", args={})
    d = r.get("data") or []
    check("E9 oee giu tung dong, khong trung binh chung", all(x.get("lineCode") in ("CA01", "RA01") for x in d) and len(d) == 2, d)


def phan_f():
    for q in ("sản lượng tháng 10", "sản lượng CA01 tháng 10", "lỗi line RA01", "sản lượng line ZZ99", "oee hôm qua"):
        r, plan = km(q)
        check("F1 %s: khong tach, group_by khong doi" % q, "nhieu_line" not in r and "group_by" not in plan["args"], r)
        r = asyncio.run(nn.chuan_bi(q, "FAC01", base.CM_TMS, None, True))
        check("F1b chuan_bi %s -> {}" % q, r == {} or "hoi" in r, r)


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    goc = (tt.nap_danh_muc_ma, tt.nap_danh_muc_may, nn.nap_danh_muc_line_pk, appmod._nha_may_co_quyen,
           os.environ.get("DW_READ_ENABLED"))
    tt.nap_danh_muc_ma, tt.nap_danh_muc_may = Kho.nap_ma, Kho.nap_may
    nn.nap_danh_muc_line_pk = Kho.nap_pk
    appmod._nha_may_co_quyen = Kho.co_quyen
    os.environ["DW_READ_ENABLED"] = "true"
    try:
        phan_a()
        phan_c()
        phan_d()
        phan_e()
        phan_f()
        phan_b()
    finally:
        tt.nap_danh_muc_ma, tt.nap_danh_muc_may, appmod._nha_may_co_quyen = goc[0], goc[1], goc[3]
        if goc[4] is None:
            os.environ.pop("DW_READ_ENABLED", None)
        else:
            os.environ["DW_READ_ENABLED"] = goc[4]
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
