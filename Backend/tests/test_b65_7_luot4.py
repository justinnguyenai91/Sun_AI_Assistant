# -*- coding: utf-8 -*-
"""B65-7 luot 4 (P0 Muse ve ten goi).

A. Cau neu >= 2 ma cung khoa da KIEM trong danh muc, moi tu noi (va/va/and/,/hoac/so voi/vs/과/와/및), hoa / thuong,
   co / khong dau, co / khong lap "line" -> params cuoi KHONG con lineCode mot ma; khoa vao `bo` + ghi chu "chua
   tach" (luat B07b vong 4). Mot ma + ma la (khong_thay) / ma nha may khac -> khong gop.
B. tim_ten_goi: co tu loai (may / machine / 설비 / 머신 / 기계, line / 라인, cong doan / 공정, model / 모델) ma ten goi
   khop khong co ung vien dung loai -> KHONG dat khoa (de tim_may xu ly). "mấy" (bao nhieu) khong phai tu loai may.
C. thuc_the.ten_tran_trung_may: ten goi da duyet khop TRAN ma danh muc may co may cung ten o TOKEN DAU -> hoi lai
   (lua chon gom ma ten goi + ma may); da chon ten goi -> khong hoi; chon may -> bo khoa ten goi.
D. Luong qua app._kiem_ma_go (danh muc gia, 0 Groq / MES / DB).
E. Noi app: bo khoa bo_ten_goi truoc khi dat _ten_goi.

Chay: python tests/test_b65_7_luot4.py (tu Backend). Khong ghi / xoa file nao.
"""
import asyncio
import io
import logging
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
os.environ.update({
    "BACKEND": "groq", "API_KEYS": "khoa-thu", "RATE_LIMIT": "100000", "ALLOW_ORIGINS": "http://localhost",
    "PORT": "8000", "REDIS_ENABLED": "false", "TOOL_SCHEMA_ENABLED": "true", "DW_READ_ENABLED": "true",
    "MES_FACTORY_BASE_URLS": '{"TMS": "http://127.0.0.1:1", "DJVN": "http://127.0.0.1:1"}',
    "EXTERNAL_API_BASE_URL": "http://khong-duoc-dung:1", "EXTERNAL_API_PREFIX": "/api/rest/v1",
    "EXTERNAL_API_TOKEN": "tokTester", "DATABASE_ENABLED": "false",
    "DATABASE_URL": "postgresql://x:x@127.0.0.1:1/khong_co"})

from app import app as appmod  # noqa: E402
from app.adapters import data_notes  # noqa: E402
from app.planner import scope_filters as sf  # noqa: E402
from app.planner import ten_goi_map as tgm  # noqa: E402
from app.planner import thuc_the as tt  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
from app.planner.semantic_resolver import SemanticResolver  # noqa: E402

fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def row(f, code, name, cls=None):
    return {"factory": f, "equipment_code": code, "equipment_name": name, "equipment_class_name": cls,
            "state": "RUNNING"}


FS_B, FS_A = "0404FS02-079-0001", "0404FS01-079-0001"
DM_DJ = [row("DJVN1", FS_B, "Fusing B (Fusing - B)"), row("DJVN1", FS_A, "Fusing A")]
DM_TMS = [row("FAC01", "TMS-016-0001", "ROT01-020 (Magnet bonding)")]
CM_TMS = tt.tao_chi_muc_ma([("line", x) for x in ("CA01", "RA01", "BA01", "BA02", "BA00", "MO01")])
CM_DJ = tt.tao_chi_muc_ma([("line", x) for x in ("GL01", "DA01", "MAG1")])


class Kho:
    ma = {"FAC01": CM_TMS, "DJVN1": CM_DJ}
    may = {"FAC01": DM_TMS, "DJVN1": DM_DJ}
    quyen = []

    @staticmethod
    async def nap_ma(fac):
        return Kho.ma.get(tt.api_code(fac), tt.tao_chi_muc_ma([]))

    @staticmethod
    async def nap_may(fac):
        return Kho.may.get(tt.api_code(fac), [])

    @staticmethod
    async def co_quyen(token, fac_api, tool_plan):
        return list(Kho.quyen)


P = Planner(SemanticResolver(), None, None)


def plan_cuoi(q, fac="TMS", line=None, chon=None, bo_ten_goi=None):
    """Chuoi nhu app.py: phan_loai_ma_go -> tim_ten_goi -> Planner._semantic_phase (_merge_ten_goi). Ke hoach gia
    LLM da dien line = ma dau (dang loi cu: giu lang le mot ma)."""
    data_notes.begin()
    kq = tt.phan_loai_ma_go(q, fac, Kho.ma[tt.api_code(fac)], chon=chon)
    ma_go = {c["ma"]: c["khoa"] for c in kq["chon"]}
    tg = tgm.tim_ten_goi(q, fac, chon=chon)
    filters = dict(tg.get("filters") or {})
    for k, v in (bo_ten_goi or {}).items():
        if filters.get(k) == v:
            filters.pop(k)
    args = {"from": "2026-08-01", "to": "2026-08-31", "factory": fac}
    if line:
        args["line"] = line
    req = {"_tool_plan": {"entity": "production", "tool": "san_luong", "args": args},
           "context": {"factoryCode": fac}, "user_input": q, "original_input": q,
           "_ten_goi_bo": dict(tg.get("bo") or {})}
    if ma_go:
        req["_ma_go"] = ma_go
    if filters:
        req["_ten_goi"] = filters
    plan = P._semantic_phase(req)
    notes = " | ".join(str(n) for n in data_notes.snapshot()["notes"])
    return plan["params"], notes, kq


def km(text, fac="DJVN", chon=None, locale="vi"):
    return asyncio.run(appmod._kiem_ma_go(text, fac, None, chon, locale, token="tok-gia"))


# ============================================================================ A. >= 2 line
def phan_a():
    for q, a, b in [("Line CA01 và RA01 tháng 8", "CA01", "RA01"), ("line ca01 va ra01 thang 8", "CA01", "RA01"),
                    ("Line CA01 and line RA01", "CA01", "RA01"), ("Line CA01, RA01", "CA01", "RA01"),
                    ("라인 CA01과 RA01 생산량", "CA01", "RA01"), ("라인 CA01와 RA01", "CA01", "RA01"),
                    ("라인 CA01 및 RA01", "CA01", "RA01"), ("CA01 hoặc RA01 tháng 8", "CA01", "RA01"),
                    ("ca01 hoac ra01", "CA01", "RA01"), ("LINE CA01 HOẶC LINE RA01", "CA01", "RA01"),
                    ("BA01 so với BA02", "BA01", "BA02"), ("ba01 so voi line ba02", "BA01", "BA02"),
                    ("line CA01 vs line RA01", "CA01", "RA01"), ("CA01 VS RA01", "CA01", "RA01"),
                    ("line CA01/RA01", "CA01", "RA01"), ("line\xa0CA01\u200b hoặc RA01", "CA01", "RA01")]:
        p, notes, kq = plan_cuoi(q, line=a)
        check("A ma_nhieu_cung_khoa %r (%s)" % (q, tt.ma_nhieu_cung_khoa(kq)),
              tt.ma_nhieu_cung_khoa(kq) == {"lineCode": [a, b]})
        check("A %r: khong con lineCode mot ma (%s)" % (q, p),
              not p.get("lineCode") and not p.get("lineCodes") and not p.get("lineName"))
        check("A %r: ghi chu nhieu ma (%s)" % (q, notes), "chưa tách" in notes and a in notes and b in notes)
    # Chu SP 19/10 (H74, chon (a)): cau DAU cua tra loi noi ro so toan nha may, chua tach theo cac line ban hoi
    for q, a, b in [("CA01 hoặc RA01 tháng 8", "CA01", "RA01"), ("BA01 so với BA02", "BA01", "BA02")]:
        plan_cuoi(q, line=a)
        data_notes.mark_truncated("/x", 5, 100)
        data_notes.mark_note("ghi chu khac", "other note")
        vi = data_notes.warnings(True, False)
        en = data_notes.warnings(False, False, lang="en")
        ko = data_notes.warnings(False, False, lang="ko")
        check("A H74 vi cau dau (%s)" % vi[:1],
              vi[0].startswith("ℹ️ Đây là số toàn nhà máy FAC01, chưa tách theo %s, %s bạn hỏi." % (a, b)))
        check("A H74 en cau dau (%s)" % en[:1],
              en[0].startswith("ℹ️ These figures are for the whole factory FAC01, not split by %s, %s" % (a, b)))
        check("A H74 ko cau dau (%s)" % ko[:1], ko[0].startswith("ℹ️ 이 수치는 공장 FAC01 전체 기준") and a in ko[0])
        check("A H74 canh bao khac van con, ghi chu khong lap (%d)" % len(vi),
              len(vi) == 3 and "Dữ liệu chưa đầy đủ" in vi[1] and "ghi chu khac" in vi[2])
    # mot ma + ma la: khong_thay, khong gop
    p, notes, kq = plan_cuoi("Line CA01 hoặc ZZ99-01 tháng 8", line="CA01")
    check("A ma la -> khong_thay (%s)" % kq["khong_thay"], kq["khong_thay"] == ["ZZ99-01"])
    check("A ma la -> khong gop", tt.ma_nhieu_cung_khoa(kq) == {} and p.get("lineCode") == "CA01"
          and "chưa tách" not in notes)
    # mot ma: giu nguyen
    p, notes, _ = plan_cuoi("line CA01 tháng 8", line="CA01")
    check("A mot ma giu lineCode", p.get("lineCode") == "CA01" and "chưa tách" not in notes)
    # line nha may khac: nha_may_khac (co quyen) / khong_thay (khong quyen), khong gop
    kq = tt.phan_loai_ma_go("Line CA01 hoặc DA01", "TMS", CM_TMS, {"DJVN1": CM_DJ})
    check("A line nha may khac -> nha_may_khac, khong gop", kq["nha_may_khac"] and tt.ma_nhieu_cung_khoa(kq) == {})
    # ma khac khoa: khong gop
    check("A ma_nhieu_cung_khoa: hai khoa khac -> {}",
          tt.ma_nhieu_cung_khoa({"chon": [{"ma": "CA01", "khoa": "lineCode"}, {"ma": "M1", "khoa": "modelCode"}]})
          == {})
    check("A ma_nhieu_cung_khoa: trung ma khac hoa -> {}",
          tt.ma_nhieu_cung_khoa({"chon": [{"ma": "CA01", "khoa": "lineCode"}, {"ma": "ca01", "khoa": "lineCode"}]})
          == {})
    check("A ma_nhieu_cung_khoa: rac khong nem loi", tt.ma_nhieu_cung_khoa(None) == {}
          and tt.ma_nhieu_cung_khoa({"chon": "x"}) == {})
    # planner truc tiep: _ma_go hai ma cung khoa -> khoa bo
    bo = Planner._ten_goi_bo({"_ten_goi_bo": {}, "original_input": "CA01 hoặc RA01",
                              "_ma_go": {"CA01": "lineCode", "RA01": "lineCode"}}, {})
    check("A _ten_goi_bo gop _ma_go (%s)" % bo, bo.get("lineCode") == ["CA01", "RA01"])


# ============================================================================ B. tim_ten_goi + tu loai
def phan_b():
    def f(q, fac):
        return tgm.tim_ten_goi(q, fac)

    r = f("Máy Magnet bonding số 1 line BA00 hôm qua", "TMS")
    check("B may magnet bonding: khong materialCode (%s)" % r, "materialCode" not in r["filters"] and not r["mo_ho"])
    for q in ("máy fusing hôm qua",):
        r = f(q, "TMS")
        check("B FAC01 %r: khong processCode (%s)" % (q, r), "processCode" not in r["filters"])
    for q in ("Máy Fusing hôm qua", "MÁY FUSING hôm qua", "may fusing hom qua", "Máy Fusing 머신 line GL01",
              "machine fusing", "머신 Fusing 어제", "기계 Fusing", "설비 Fusing", "thiết bị fusing"):
        r = f(q, "DJVN1")
        check("B DJVN1 %r: khong processCode (%s)" % (q, r), "processCode" not in r["filters"] and not r["mo_ho"])
    r = f("설비 Fusing B 어제", "DJVN1")
    check("B 설비 Fusing B -> may (%s)" % r, r["filters"].get("equipmentCode") == FS_B
          and "processCode" not in r["filters"])
    r = f("line Magnet hôm qua", "DJVN1")
    check("B line Magnet DJVN1 -> MAG1 (%s)" % r, r["filters"].get("lineCode") == "MAG1")
    r = f("라인 Magnet 어제", "DJVN1")
    check("B 라인 Magnet -> MAG1 (%s)" % r, r["filters"].get("lineCode") == "MAG1")
    r = f("공정 fusing 어제", "DJVN1")
    check("B 공정 fusing -> 1411 (%s)" % r, r["filters"].get("processCode") == "1411")
    r = f("công đoạn fusing hôm qua", "DJVN1")
    check("B cong doan fusing -> 1411", r["filters"].get("processCode") == "1411")
    r = f("line fusing hôm qua", "DJVN1")
    check("B line fusing: khong co line ten fusing -> khong processCode (%s)" % r, "processCode" not in r["filters"])
    r = f("BASE tháng 8", "TMS")
    check("B BASE tran nhu cu: hoi lai (%s)" % r, len(r["mo_ho"]) >= 2)
    r = f("hôm qua mấy main box lỗi", "TMS")
    check("B 'mấy' khong phai tu loai may: main box van hoi lai (%s)" % len(r["mo_ho"]), len(r["mo_ho"]) >= 2)
    r = f("Máy STA01-040 hôm qua", "TMS")
    check("B ma co gach giu nguyen: hai may van hoi lai (%s)" % r, len(r["mo_ho"]) == 2)
    r = f("line rotor a tháng 8", "TMS")
    check("B line rotor a giu RA01", r["filters"].get("lineCode") == "RA01")


# ============================================================================ C. ten_tran_trung_may
def phan_c():
    r = tt.ten_tran_trung_may("fusing hôm qua", "DJVN1", DM_DJ)
    vals = [o["ma"] for o in r.get("hoi") or []]
    check("C fusing tran DJVN1 -> hoi (%s)" % vals, "1411" in vals and FS_B in vals and FS_A in vals)
    check("C lua chon co khoa", all(o.get("khoa") for o in r.get("hoi") or []))
    for q in ("FUSING hôm qua", "Fusing tháng 8 thế nào"):
        check("C %r -> hoi" % q, bool(tt.ten_tran_trung_may(q, "DJVN", DM_DJ).get("hoi")))
    check("C fusing FAC01 -> {} ", tt.ten_tran_trung_may("fusing hôm qua", "FAC01", DM_TMS) == {})
    check("C fusing FAC01 khong bia cong doan", "processCode" not in tgm.tim_ten_goi("fusing hôm qua", "FAC01")["filters"])
    check("C Fusing B tran -> khong hoi", tt.ten_tran_trung_may("Fusing B hôm qua", "DJVN1", DM_DJ) == {})
    check("C cong doan fusing -> khong hoi", tt.ten_tran_trung_may("công đoạn fusing hôm qua", "DJVN1", DM_DJ) == {})
    check("C may fusing -> khong hoi (tim_may lo)", tt.ten_tran_trung_may("máy fusing hôm qua", "DJVN1", DM_DJ) == {})
    check("C chon 1411 -> khong hoi", tt.ten_tran_trung_may("fusing hôm qua", "DJVN1", DM_DJ, ["1411"]) == {})
    r = tt.ten_tran_trung_may("fusing hôm qua", "DJVN1", DM_DJ, [FS_B])
    check("C chon may -> bo_ten_goi (%s)" % r, r.get("bo_ten_goi") == {"processCode": "1411"}
          and [m["ma"] for m in r.get("may") or []] == [FS_B] and not r.get("hoi"))
    check("C chon rac -> van hoi", bool(tt.ten_tran_trung_may("fusing hôm qua", "DJVN1", DM_DJ, ["ZZZ"]).get("hoi")))
    dm_x = [row("DJVN1", "X-1", "Fusingx 01"), row("DJVN1", "X-2", "ABC-01 (Prefusing B)")]
    check("C chuoi con (fusingx / prefusing) khong tinh", tt.ten_tran_trung_may("fusing hôm qua", "DJVN1", dm_x) == {})
    dm_y = [row("DJVN1", "Y-1", "0404FS09-079-0001 Fusing C")]
    r = tt.ten_tran_trung_may("fusing hôm qua", "DJVN1", dm_y)
    check("C token dau sau ma dau ten -> hoi", [o["ma"] for o in r.get("hoi") or []] == ["1411", "Y-1"])
    check("C NBSP / ZWSP quanh ten -> hoi", bool(tt.ten_tran_trung_may("\xa0fusing\u200b hôm qua", "DJVN1", DM_DJ).get("hoi")))
    import time as _t
    t0 = _t.monotonic()
    dai = "fusing " * 3000 + "hôm qua"
    r = tt.ten_tran_trung_may(dai, "DJVN1", DM_DJ)
    tgm.tim_ten_goi("máy " * 3000 + "fusing", "DJVN1")
    check("C cau dai ~20k ky tu < 2 s (%.2f)" % (_t.monotonic() - t0), _t.monotonic() - t0 < 2 and r.get("hoi"))
    check("C danh muc rong / rac -> {}", tt.ten_tran_trung_may("fusing", "DJVN1", []) == {}
          and tt.ten_tran_trung_may("fusing", "DJVN1", None) == {} and tt.ten_tran_trung_may(None, "DJVN1", DM_DJ) == {})
    goc = tt._cfg_load()["ten_tran_trung_may"]
    try:
        tt._cfg_load()["ten_tran_trung_may"] = False
        check("C tat luat yaml -> {}", tt.ten_tran_trung_may("fusing hôm qua", "DJVN1", DM_DJ) == {})
    finally:
        tt._cfg_load()["ten_tran_trung_may"] = goc
    # chuoi: chon may -> equipmentCode, khong processCode; chon 1411 -> processCode
    p, _, _ = plan_cuoi("fusing hôm qua", fac="DJVN", chon=["1411"])
    check("C chon 1411 -> processCode=1411 (%s)" % p, p.get("processCode") == "1411")
    r = tt.ten_tran_trung_may("fusing hôm qua", "DJVN1", DM_DJ, [FS_B])
    data_notes.begin()
    tg = tgm.tim_ten_goi("fusing hôm qua", "DJVN1", chon=[FS_B])
    filters = {k: v for k, v in tg["filters"].items() if r["bo_ten_goi"].get(k) != v}
    plan = P._semantic_phase({"_tool_plan": {"entity": "production", "tool": "san_luong",
                                             "args": {"from": "2026-08-01", "to": "2026-08-01", "factory": "DJVN"}},
                              "context": {"factoryCode": "DJVN"}, "user_input": "fusing hôm qua",
                              "original_input": "fusing hôm qua", "_ten_goi_bo": {}, "_ten_goi": filters,
                              "_ma_go": {FS_B: "equipmentCode"}})
    check("C chon may -> equipmentCode, khong processCode (%s)" % plan["params"],
          plan["params"].get("equipmentCode") == FS_B and "processCode" not in plan["params"])


# ============================================================================ D. qua _kiem_ma_go
def phan_d():
    r = km("fusing hôm qua")
    h = r.get("hoi") or ("", "", None)
    vals = [o["value"] for o in h[2] or []]
    check("D fusing tran -> ten_nhieu_loai (%s)" % (h[0],), h[0] == "ten_nhieu_loai")
    check("D lua chon value = ma (%s)" % vals, "1411" in vals and FS_B in vals and FS_A in vals)
    check("D cau vi co ten nha may", "Fusing" in h[1] or "fusing" in h[1].lower())
    h = (km("fusing yesterday", locale="en").get("hoi") or ("", "", None))
    check("D cau en", h[0] == "ten_nhieu_loai" and "which" in h[1].lower())
    r = km("fusing hôm qua", chon=["1411"])
    check("D chon 1411 -> khong hoi, khong bo (%s)" % r, not r.get("hoi") and not r.get("bo_ten_goi"))
    r = km("fusing hôm qua", chon=[FS_B])
    check("D chon may -> bo_ten_goi + ma_go may (%s)" % r, r.get("bo_ten_goi") == {"processCode": "1411"}
          and r.get("ma_go") == {FS_B: "equipmentCode"} and not r.get("hoi"))
    r = km("Fusing A hôm qua")
    check("D Fusing A (tim_may chot) -> bo_ten_goi, khong hoi (%s)" % r,
          not r.get("hoi") and r.get("bo_ten_goi") == {"processCode": "1411"} and r.get("ma_go") == {FS_A: "equipmentCode"})
    r = km("máy fusing hôm qua")
    check("D may fusing -> may_mo_ho (%s)" % ((r.get("hoi") or ("",))[0],), (r.get("hoi") or ("",))[0] == "may_mo_ho")
    r = km("fusing hôm qua", fac="TMS")
    check("D FAC01 fusing -> khong hoi (%s)" % r, not r.get("hoi") and not r.get("bo_ten_goi"))
    r = km("Line CA01 hoặc RA01 tháng 8", fac="TMS")
    check("D hai line -> ma_go hai ma (%s)" % r, r.get("ma_go") == {"CA01": "lineCode", "RA01": "lineCode"})
    Kho.quyen = []
    r = km("Line CA01 hoặc DA01 tháng 8", fac="TMS")
    check("D line nha may khac khong quyen -> chi CA01 (%s)" % r, r.get("ma_go") == {"CA01": "lineCode"}
          and "DA01" in (r.get("kq") or {}).get("khong_thay", []))
    Kho.quyen = ["DJVN1"]
    r = km("Line CA01 hoặc DA01 tháng 8", fac="TMS")
    check("D line nha may khac co quyen -> hoi goi y", (r.get("hoi") or ("",))[0] == "ma_go_nha_may_khac")
    Kho.quyen = []


# ============================================================================ E. noi app
def phan_e():
    s = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
    i = s.find('planner_request["_ten_goi"] = dict(_tg["filters"])')
    j = s.rfind('_r_mg.get("bo_ten_goi")', 0, i)
    check("E bo khoa bo_ten_goi truoc khi dat _ten_goi", i > 0 and j > 0 and i - j < 600)
    # chay dung doan ma do (tu "for _k_bo" toi truoc dong dat _ten_goi) tren du lieu gia
    a = s.rfind("for _k_bo", 0, i)
    k = s.rfind("if _tg and _tg.get(\"filters\"):", 0, i)
    doan = "\n".join(x[8:] for x in s[a - 8:k].splitlines())
    for r_mg, tg, mong in [({"bo_ten_goi": {"processCode": "1411"}}, {"filters": {"processCode": "1411", "lineCode": "GL01"}},
                            {"lineCode": "GL01"}),
                           ({"bo_ten_goi": {"processCode": "1411"}}, {"filters": {"processCode": "9999"}},
                            {"processCode": "9999"}),
                           ({}, {"filters": {"processCode": "1411"}}, {"processCode": "1411"})]:
        ns = {"_r_mg": r_mg, "_tg": tg}
        try:
            exec(doan, ns)
            ok = ns["_tg"]["filters"] == mong
        except Exception as e:  # noqa: BLE001
            ok = False
            print("   ", type(e).__name__, e)
        check("E doan bo khoa %s -> %s (%s)" % (r_mg, mong, tg["filters"]), ok)
    ns = {"_r_mg": {"bo_ten_goi": {"processCode": "1411"}}, "_tg": None}
    exec(doan, ns)
    check("E _tg None khong nem loi", ns["_tg"] is None)


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    goc = (tt.nap_danh_muc_ma, tt.nap_danh_muc_may, appmod._nha_may_co_quyen, sf._FACTORY_CACHE,
           os.environ.get("DW_READ_ENABLED"))
    tt.nap_danh_muc_ma, tt.nap_danh_muc_may = Kho.nap_ma, Kho.nap_may
    appmod._nha_may_co_quyen = Kho.co_quyen
    # thieu danh sach nha may that -> "CA01" bi coi la ma nha may, ket qua gia
    sf._FACTORY_CACHE = {"FAC01", "DJVN1"}
    try:
        for ph in (phan_a, phan_b, phan_c, phan_d, phan_e):
            try:
                ph()
            except Exception as e:  # noqa: BLE001 — mot phan vo khong che phan khac
                check("%s nem loi %s: %s" % (ph.__name__, type(e).__name__, e), False)
    finally:
        tt.nap_danh_muc_ma, tt.nap_danh_muc_may, appmod._nha_may_co_quyen, sf._FACTORY_CACHE = goc[:4]
        if goc[4] is None:
            os.environ.pop("DW_READ_ENABLED", None)
        else:
            os.environ["DW_READ_ENABLED"] = goc[4]
    print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
    sys.exit(1 if fails else 0)
