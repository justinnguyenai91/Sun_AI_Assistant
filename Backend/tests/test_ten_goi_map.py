# -*- coding: utf-8 -*-
"""Kiem thu B07b — ten goi da duyet (config/ten_goi.yaml) -> bo loc ma; --sinh-alias; hoi lai khi mo ho.

Chay:  python tests/test_ten_goi_map.py      (tu thu muc Backend). Khong goi LLM / MES / DB.
Dap an tinh lai TU CSV (docs/ten-goi/ung-vien-B07.csv), khong tu YAML, de YAML sinh sai cung bi bat.
"""
import io
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.adapters import data_notes  # noqa: E402
from app.dw import ten_goi as tg  # noqa: E402
from app.planner import ten_goi_map as tm  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
from app.planner.scope_filters import apply_scope_filters, extract_scope_filters  # noqa: E402
from app.response_blocks import answer_kind, build_blocks  # noqa: E402

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CSV = os.path.join(BACKEND, "..", "docs", "ten-goi", "ung-vien-B07.csv")
YAML = os.path.join(BACKEND, "app", "config", "ten_goi.yaml")

fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def tim(q, fac, chon=None):
    return tm.tim_ten_goi(q, fac, chon=chon)


def ma_mo_ho(r):
    return sorted(o["ma"] for o in r["mo_ho"])


ROUTE = {"FAC01": "TMS", "DJVN1": "DJVN"}
TU_LOAI = {"line": "line", "máy": "máy", "model": "model", "vật tư": "vật tư", "công đoạn": "công đoạn", "NCC": "ncc"}
KHOA = {"line": "lineCode", "máy": "equipmentCode", "model": "modelCode", "vật tư": "materialCode",
        "công đoạn": "processCode", "NCC": "partnerCode"}
NGAN = {"motor", "base", "press", "magnet", "cover", "shaft"}

rows = tg.doc_csv(CSV)
dung = [r for r in rows if r["dung_sai"] == "dung"]
sai = [r for r in rows if r["dung_sai"] == "sai"]

# ------------------------------------------------------------------ 1. YAML dung la 89 dong dung cua CSV
check("CSV 89 dung / 4 sai (%d/%d)" % (len(dung), len(sai)), len(dung) == 89 and len(sai) == 4)
check("4 dong sai la 11/20/21/85", sorted(int(r["stt"]) for r in sai) == [11, 20, 21, 85])
import yaml  # noqa: E402

with open(YAML, encoding="utf-8") as f:
    items = yaml.safe_load(f)["ten_goi"]
check("YAML 89 muc (%d)" % len(items), len(items) == 89)
check("YAML ghi so dong nguon", [it["dong"] for it in items] == [int(r["stt"]) for r in dung])
check("YAML ma la chuoi (06S1, 0208, 1457 khong thanh so)", all(isinstance(it["ma"], str) for it in items))
check("YAML ma dung CSV", [(it["nha_may"], it["loai"], it["ma"]) for it in items]
      == [(r["nha_may"], r["loai"], r["ma"]) for r in dung])
dong_yaml = {it["dong"] for it in items}
for r in sai:
    check("dong sai %s khong co trong YAML" % r["stt"], int(r["stt"]) not in dong_yaml)
    check("ten sai '%s' khong vao YAML" % r["ten_goi"],
          all(tg.khoa(it["ten_goi"]) != tg.khoa(r["ten_goi"]) for it in items))
    # vd "model 10101-RA1": ten goi khong duoc khop (ma van do regex rieng lo, khong phai viec cua ban do ten)
    res = tim("sản lượng %s tháng 8/2026 %s" % (r["ten_goi"], ROUTE[r["nha_may"]]), ROUTE[r["nha_may"]])
    check("ten sai '%s' khong ra ma (%s)" % (r["ten_goi"], res), not res["filters"] and not res["mo_ho"])

# ------------------------------------------------------------------ 2. 89 cap ten -> ma
nhom = {}
for r in dung:
    nhom.setdefault((r["nha_may"], tm.chuan(r["ten_goi"])), []).append(r)

for r in dung:
    fac = ROUTE[r["nha_may"]]
    k = tm.chuan(r["ten_goi"])
    g = nhom[(r["nha_may"], k)]
    nhieu_loai = len({x["loai"] for x in g}) > 1
    co_tu_loai = any(k.startswith(tm.chuan(w) + " ") for w in TU_LOAI.values())
    if (k in NGAN or nhieu_loai) and not co_tu_loai:
        q = "sản lượng %s %s tháng 8/2026 %s" % (TU_LOAI[r["loai"]], r["ten_goi"], fac)
        want = {x["ma"] for x in g if x["loai"] == r["loai"]}
    else:
        q = "sản lượng %s tháng 8/2026 %s" % (r["ten_goi"], fac)
        want = {x["ma"] for x in g}
    res = tim(q, fac)
    if len(want) == 1:
        ok = res["filters"] == {KHOA[r["loai"]]: r["ma"]} and not res["mo_ho"]
    else:
        ok = not res["filters"] and set(ma_mo_ho(res)) == want
    check("dong %s '%s' -> %s (nhan %s / %s)" % (r["stt"], q, sorted(want), res["filters"], ma_mo_ho(res)), ok)

# ------------------------------------------------------------------ 3. mo ho -> hoi lai, du ma
for ten, fac, n in [("main box", "TMS", 5), ("YOKE", "DJVN", 6), ("front flange", "DJVN", 6),
                    ("LEAD WIRE ASSY", "TMS", 2), ("CAS01-110", "TMS", 2), ("STA01-040", "TMS", 2),
                    ("line BASE", "DJVN", 2)]:
    res = tim("sản lượng %s tháng 8/2026 %s" % (ten, fac), fac)
    check("mo ho '%s' %s: %d ma (nhan %s)" % (ten, fac, n, ma_mo_ho(res)), len(res["mo_ho"]) == n
          and not res["filters"])
    check("mo ho '%s': moi lua chon co nhan ma — ten" % ten,
          all(tm.nhan_lua_chon(o).startswith(o["ma"] + " — ") for o in res["mo_ho"]))
# chon mot ma tu khoi clarify -> het mo ho
res = tim("sản lượng main box tháng 8/2026 TMS", "TMS", chon="10106-PB1-A")
check("chon 10106-PB1-A -> materialCode (%s)" % res, res["filters"] == {"materialCode": "10106-PB1-A"}
      and not res["mo_ho"])
res = tim("sản lượng main box tháng 8/2026 TMS", "TMS", chon="KHONG-CO")
check("chon ma la -> van hoi lai", len(res["mo_ho"]) == 5)

# ------------------------------------------------------------------ 4. cong doan 1457: mot ma, khong line
for ten in ("công đoạn 1457", "công đoạn rotor balance", "công đoạn balance 126a"):
    res = tim("sản lượng %s tháng 8/2026 DJVN" % ten, "DJVN")
    check("'%s' -> processCode 1457, khong lineCode (%s)" % (ten, res),
          res["filters"] == {"processCode": "1457"} and not res["mo_ho"])

# ------------------------------------------------------------------ 5. ten trung giua hai loai
TRUNG = [
    ("TMS", "SHAFT", [("model", {"modelCode": "10101-C02"}), ("công đoạn", {"processCode": "06S1"})],
     ["06S1", "10101-C02"]),
    ("TMS", "BASE", [("line", {"lineCode": "BA00"}), ("công đoạn", {"processCode": "10BA"})], ["10BA", "BA00"]),
    ("TMS", "vĩ kiet", [("ncc", {"partnerCode": "CTVK"}), ("công đoạn", {"processCode": "1398"}),
                        ("nhà cung cấp", {"partnerCode": "CTVK"})], ["1398", "CTVK"]),
    ("TMS", "REAR COVER", [("model", {"modelCode": "10106-C04"}), ("vật tư", {"materialCode": "T214548"})],
     ["10106-C04", "T214548"]),
]
for fac, ten, theo_tu, ca_hai in TRUNG:
    for tu, want in theo_tu:
        res = tim("sản lượng %s %s tháng 8/2026 %s" % (tu, ten, fac), fac)
        check("'%s %s' -> %s (nhan %s)" % (tu, ten, want, res), res["filters"] == want and not res["mo_ho"])
    res = tim("sản lượng %s tháng 8/2026 %s" % (ten, fac), fac)
    check("'%s' khong tu loai -> hoi lai %s (nhan %s)" % (ten, ca_hai, ma_mo_ho(res)),
          ma_mo_ho(res) == ca_hai and not res["filters"])
# DJVN REAR COVER chi la model -> khong hoi
res = tim("tồn kho REAR COVER tháng 8/2026 DJVN", "DJVN")
check("REAR COVER DJVN chi model", res["filters"] == {"modelCode": "10106-C04"})

# ------------------------------------------------------------------ 6. khong dau, hoa/thuong, nhay don
for q, fac, want in [("SAN LUONG LINE ROTOR A THANG 8/2026", "TMS", {"lineCode": "RA01"}),
                     ("san luong Line Rotor A thang 8/2026", "TMS", {"lineCode": "RA01"}),
                     ("nhập kho ncc vi kiet tháng 8/2026", "TMS", {"partnerCode": "CTVK"}),
                     ("NCC THUAN PHAT HUNG tháng 8/2026", "DJVN", {"partnerCode": "THUA"}),
                     ("tồn MOTOR ASSY tháng 8/2026", "DJVN", {"materialCode": "5503-M00-000"}),
                     ("tồn motor ass’y tháng 8/2026", "DJVN", {"materialCode": "5503-M00-000"}),
                     ("ncc  box-pak   viet nam tháng 8/2026", "TMS", {"partnerCode": "BPVN"})]:
    res = tim(q, fac)
    check("'%s' -> %s (nhan %s)" % (q, want, res), res["filters"] == want and not res["mo_ho"])
res = tim("san luong MAIN BOX thang 8/2026", "TMS")
check("MAIN BOX hoa -> 5 ma", len(res["mo_ho"]) == 5)

# ------------------------------------------------------------------ 7. cum dai nhat truoc, ranh gioi tu, nha may
res = tim("sản lượng ROTOR BELL-BTP tháng 8/2026 TMS", "TMS")
check("ROTOR BELL-BTP khong bi ROTOR BELL an (%s)" % res, res["filters"] == {"modelCode": "10101-R01-BTP"})
res = tim("sản lượng máy magnet bonding số 16 tháng 8/2026 TMS", "TMS")
check("may magnet bonding so 16 thang vat tu magnet bonding (%s)" % res,
      res["filters"] == {"equipmentCode": "TMS-016-0001"})
res = tim("sản lượng line CA010 tháng 8/2026 TMS", "TMS")
check("line CA010 khong khop line CA01", not res["filters"] and not res["mo_ho"])
res = tim("sản lượng Balance fan 12 tháng 8/2026 DJVN", "DJVN")
check("Balance fan 12 khong khop Balance fan 1", not res["filters"])
res = tim("sản lượng line rotor a tháng 8/2026 DJVN", "DJVN")
check("ten TMS khong khop o DJVN", not res["filters"] and not res["mo_ho"])
res = tim("sản lượng line rotor a tháng 8/2026", "FAC01_CLOUD")
check("FAC01_CLOUD dung ten FAC01", res["filters"] == {"lineCode": "RA01"})
check("khong nha may -> rong", tim("line rotor a", None) == {"filters": {}, "mo_ho": []})
check("nha may la -> rong", tim("line rotor a", "XYZ9") == {"filters": {}, "mo_ho": []})
res = tim("so sánh line rotor a với ncc balakan tháng 8/2026 TMS", "TMS")
check("hai ten trong mot cau (%s)" % res, res["filters"] == {"lineCode": "RA01", "partnerCode": "BALA"})
res = tim("line rotor a và main box tháng 8/2026 TMS", "TMS")
check("con ten mo ho -> hoi, chua loc", len(res["mo_ho"]) == 5 and not res["filters"])

# ------------------------------------------------------------------ 8. cau doi chung khong khop nham
for q in ("báo cáo motor tháng 8 có gì", "tồn kho tháng 8/2026", "OEE theo line tháng 8/2026",
          "sản lượng tháng 8/2026 theo line", "tỷ lệ lỗi theo model tháng 8/2026",
          "nhập kho theo nhà cung cấp tháng 8/2026", "database cover recover tháng 8/2026"):
    for fac in ("TMS", "DJVN"):
        res = tim(q, fac)
        check("doi chung '%s' %s khong khop (%s)" % (q, fac, res), not res["filters"] and not res["mo_ho"])
# ten ngan: khong co tu loai -> khong loc; co tu loai -> loc
for q, fac in [("sản lượng motor tháng 8/2026", "TMS"), ("lỗi magnet bonding tháng 8/2026", "DJVN"),
               ("sản lượng press tháng 8/2026", "DJVN"), ("báo cáo cover tháng 8/2026", "DJVN"),
               ("sản lượng base tháng 8/2026", "DJVN"), ("sản lượng shaft tháng 8/2026", "DJVN")]:
    res = tim(q, fac)
    check("ten ngan khong tu loai '%s' %s -> khong loc (%s)" % (q, fac, res), not res["filters"]
          and not res["mo_ho"])
for q, fac, want in [("sản lượng line motor tháng 8/2026", "TMS", {"lineCode": "MO01"}),
                     ("sản lượng line press tháng 8/2026", "DJVN", {"lineCode": "PR01"}),
                     ("sản lượng chuyền magnet tháng 8/2026", "DJVN", {"lineCode": "MAG1"}),
                     ("lỗi model cover tháng 8/2026", "DJVN", {"modelCode": "5020-C04"}),
                     ("sản lượng line shaft tháng 8/2026", "DJVN", {"lineCode": "SH01"})]:
    res = tim(q, fac)
    check("ten ngan co tu loai '%s' -> %s (nhan %s)" % (q, want, res), res["filters"] == want)
res = tim("sản lượng model motor tháng 8/2026", "TMS")
check("tu loai sai (model motor) -> khong loc", not res["filters"] and not res["mo_ho"])

# ------------------------------------------------------------------ 9. planner: tron vao params
for q, fac in [("line rotor a TMS", "TMS"), ("sản lượng line rotor a tháng 8/2026 TMS", "TMS")]:
    plan = {"params": dict(extract_scope_filters(q))}
    had_name = "lineName" in plan["params"]
    Planner._merge_ten_goi(plan, {"_ten_goi": tim(q, fac)["filters"]})
    check("'%s' -> lineCode RA01, bo lineName (truoc co lineName=%s; %s)" % (q, had_name, plan["params"]),
          plan["params"].get("lineCode") == "RA01" and "lineName" not in plan["params"])
plan = {"params": {"lineCode": "CA01"}}
Planner._merge_ten_goi(plan, {"_ten_goi": {"lineCode": "RA01", "materialCode": "TB2236"}})
check("ma go thang thang ten goi (setdefault)", plan["params"] == {"lineCode": "CA01", "materialCode": "TB2236"})
plan = {"params": {"lineName": "rotor"}}
Planner._merge_ten_goi(plan, {})
check("khong ten goi -> params giu nguyen", plan["params"] == {"lineName": "rotor"})
plan = {"entity": None}
Planner._merge_ten_goi(plan, {})
check("plan khong params, khong ten goi -> khong them gi", plan == {"entity": None})

# ------------------------------------------------------------------ 10. loc dong + ghi chu khi khong loc duoc
data_notes.begin()
rs = [{"material": "TB2236", "qty": 1}, {"material": "T214548", "qty": 2}]
out = apply_scope_filters(list(rs), {"materialCode": "TB2236"})
check("loc theo materialCode", out == [rs[0]])
check("co cot vat tu -> khong ghi chu", data_notes.snapshot()["notes"] == [])
data_notes.begin()
rs = [{"lineCode": "CA01", "qty": 1}, {"lineCode": "MO01", "qty": 2}]
out = apply_scope_filters(list(rs), {"partnerCode": "CTVK", "factoryCode": "FAC01"})
notes = data_notes.snapshot()["notes"]
check("khong cot NCC -> giu bang", out == rs)
check("khong cot NCC -> ghi chu noi ro (%s)" % notes, len(notes) == 1 and "CTVK" in notes[0][0]
      and "chưa lọc được" in notes[0][0])
check("ghi chu ra canh bao", any("CTVK" in w for w in data_notes.warnings(True, False)))
data_notes.begin()
apply_scope_filters([{"model": "10101-C02"}, {"model": "X"}], {"modelCode": "10101-C02"})
check("co cot model -> khong ghi chu", data_notes.snapshot()["notes"] == [])
data_notes.begin()
apply_scope_filters([], {"materialCode": "TB2236"})
check("bang rong -> khong ghi chu", data_notes.snapshot()["notes"] == [])

# cong doan / may (vong 2): bang khong co cot -> giu bang + noi ro pham vi THAT cua so
data_notes.begin()
rs = [{"lineCode": "ARMA", "qty": 1}, {"lineCode": "ARMB", "qty": 2}]
out = apply_scope_filters(list(rs), {"processCode": "1457", "factoryCode": "DJVN1"})
notes = data_notes.snapshot()["notes"]
check("khong cot cong doan -> giu bang", out == rs)
check("khong cot cong doan -> ghi chu toan nha may (%s)" % notes, len(notes) == 1
      and "chưa lọc được theo công đoạn 1457" in notes[0][0] and "toàn nhà máy DJVN1" in notes[0][0])
check("ghi chu tieng Anh", "whole factory DJVN1" in notes[0][1])
data_notes.begin()
rs = [{"lineCode": "CA01", "qty": 1}, {"lineCode": "MO01", "qty": 2}]
out = apply_scope_filters(list(rs), {"equipmentCode": "TMS-016-0001", "lineCode": "CA01", "factoryCode": "FAC01"})
notes = data_notes.snapshot()["notes"]
check("line van loc duoc khi may khong loc duoc", out == [rs[0]])
check("khong cot may, co line -> pham vi la line (%s)" % notes, len(notes) == 1
      and "chưa lọc được theo máy TMS-016-0001" in notes[0][0] and "toàn line CA01" in notes[0][0])
data_notes.begin()
apply_scope_filters([{"qty": 1}], {"processCode": "1457"})
notes = data_notes.snapshot()["notes"]
check("khong nha may -> toan bang (%s)" % notes, len(notes) == 1 and "toàn bảng" in notes[0][0])
data_notes.begin()
out = apply_scope_filters([{"processCode": "1457", "q": 1}, {"processCode": "1411", "q": 2}],
                          {"processCode": "1457", "factoryCode": "DJVN1"})
check("co cot cong doan -> loc, khong ghi chu", out == [{"processCode": "1457", "q": 1}]
      and data_notes.snapshot()["notes"] == [])
data_notes.begin()
apply_scope_filters([{"equipment": {"code": "TMS-016-0001"}}], {"equipmentCode": "TMS-016-0001"})
check("co cot may (dict) -> khong ghi chu", data_notes.snapshot()["notes"] == [])

# modelCode o duong schema (tool_selector da dat modelCode tu truoc B07b): bang khong co cot model -> khong mat
# dong, co ghi chu
from app.planner import tool_selector  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402

sp = tool_selector.to_semantic_plan({"entity": "production", "args": {
    "factory": "FAC01", "from": "2026-08-01", "to": "2026-08-31", "model": "10101-C02", "group_by": ["line"]}},
    "sản lượng model 10101-C02 tháng 8/2026 theo line")
ep = DecisionEngine().decide(sp)
check("schema -> filters co modelCode (%s)" % ep.get("filters"), (ep.get("filters") or {}).get("modelCode") == "10101-C02")
data_notes.begin()
rs = [{"lineCode": "CA01", "totalActualQty": 10}, {"lineCode": "MO01", "totalActualQty": 20},
      {"lineCode": "RA01", "totalActualQty": 30}]
out = apply_scope_filters([dict(r) for r in rs], dict(ep["filters"]))
notes = data_notes.snapshot()["notes"]
check("schema modelCode, bang theo line khong cot model -> du 3 dong", out == rs)
check("schema modelCode -> ghi chu (%s)" % notes, len(notes) == 1 and "model 10101-C02" in notes[0][0]
      and "toàn nhà máy FAC01" in notes[0][0])

# ------------------------------------------------------------------ 10b. checker eval (khong goi Sun)
sys.path.insert(0, os.path.join(BACKEND, "tests", "eval"))
import run_eval  # noqa: E402

opts = tim("sản lượng main box tháng 8/2026 TMS", "TMS")["mo_ho"]
_name_resp = {"needs_name": True, "chat_text": "q",
              "name_options": [{"value": o["ma"], "label": tm.nhan_lua_chon(o), "group": o["loai"]} for o in opts]}
_name_resp["blocks"] = build_blocks(_name_resp)
ma5 = [o["ma"] for o in opts]
ck = run_eval.Checker({"id": "x"}, _name_resp)
check("checker hoi_ten_goi du ma -> dat", ck.hoi_ten_goi(list(reversed(ma5))) == [])
check("checker hoi_ten_goi thieu ma -> sai", ck.hoi_ten_goi(ma5[:4]) != [])
check("checker hoi_ten_goi thua ma -> sai", ck.hoi_ten_goi(ma5 + ["X"]) != [])
_r2 = dict(_name_resp, blocks=[])
check("checker hoi_ten_goi thieu khoi clarify -> sai", run_eval.Checker({}, _r2).hoi_ten_goi(ma5) != [])
_r3 = {"decision": {"filters": {"lineCode": "RA01"}}, "planner_result": {"data": [{"a": 1}]}}
check("checker hoi_ten_goi khong needs_name -> sai", run_eval.Checker({}, _r3).hoi_ten_goi(ma5) != [])
ck = run_eval.Checker({}, _r3)
check("checker bo_loc dung ma -> dat", ck.bo_loc({"lineCode": "RA01"}) == [])
check("checker bo_loc sai ma -> sai", ck.bo_loc({"lineCode": "RA02"}) != [])
check("checker bo_loc null + khong co -> dat", ck.bo_loc({"processCode": None}) == [])
check("checker bo_loc null + co -> sai", ck.bo_loc({"lineCode": None}) != [])
check("checker bo_loc thieu khoa -> sai", ck.bo_loc({"materialCode": "TB2236"}) != [])
with open(os.path.join(BACKEND, "tests", "eval", "cases_tengoi.yaml"), encoding="utf-8") as f:
    _ev = yaml.safe_load(f)["cases"]
_known = {n for n in dir(run_eval.Checker) if not n.startswith("_")}
check("moi khoa expect cua cases_tengoi co checker",
      all(k in _known for c in _ev for k in (c.get("expect") or {})))
for c in _ev:
    hk = (c.get("expect") or {}).get("hoi_ten_goi")
    if hk:
        r = tim(c["question"], c["factory"])
        check("eval %s: hoi_ten_goi = ban do (%s)" % (c["id"], hk), sorted(o["ma"] for o in r["mo_ho"]) == sorted(hk))

# ------------------------------------------------------------------ 10c. vong 3: danh sach chon, ma go san, toc do
q2 = "tồn kho rear cover và main box tháng 8/2026"
r = tim(q2, "TMS")
check("hai ten mo ho: hoi ten dau truoc", ma_mo_ho(r) == ["10106-C04", "T214548"])
r = tim(q2, "TMS", chon=["10106-C04"])
check("hai ten mo ho: chot ten dau -> chi hoi ten con lai", len(r["mo_ho"]) == 5
      and all(o["ten_goi"] == "main box" for o in r["mo_ho"]))
r = tim(q2, "TMS", chon=["10106-C04", "T695201-PB1-A"])
check("hai ten mo ho: du hai ma -> het hoi (%s)" % r,
      r["filters"] == {"modelCode": "10106-C04", "materialCode": "T695201-PB1-A"} and not r["mo_ho"])
r = tim(q2, "TMS", chon=["T695201-PB1-A", "10106-C04"])
check("thu tu ma trong danh sach khong quan trong", not r["mo_ho"] and len(r["filters"]) == 2)
r = tim(q2, "TMS", chon="10106-C04")
check("chuoi don (FE cu) = danh sach mot ma", len(r["mo_ho"]) == 5)
q3 = "so sánh sản lượng CAS01-110 và STA01-040 tháng 8/2026"
r = tim(q3, "TMS", chon=["TMS-029-0001", "TMS-020-0001"])
# vong 4: hai ma cung khoa -> KHONG loc khoa do (truoc la setdefault giu ma dau = so cua mot may) + ghi chu
check("hai may mo ho: du hai ma -> het hoi, khong loc may (%s)" % r, not r["mo_ho"] and r["filters"] == {})
check("hai may mo ho: ghi chu ca hai ma", len(r.get("ghi_chu") or []) == 1
      and "TMS-029-0001, TMS-020-0001" in r["ghi_chu"][0][0] and "toàn nhà máy FAC01" in r["ghi_chu"][0][0])
for q, khoa, ma, ten in [
        ("so sánh sản lượng STA01-010 và máy magnet bonding số 16 tháng 8/2026", "equipmentCode",
         "TMS-013-0001, TMS-016-0001", "2 máy"),
        ("so sánh nhập kho ncc balakan và ncc moretto tháng 8/2026", "partnerCode", "BALA, MRTO", "2 nhà cung cấp"),
        ("so sánh sản lượng line rotor a và line stator a tháng 8/2026", "lineCode", "RA01, SA01", "2 line")]:
    r = tim(q, "TMS")
    g = r.get("ghi_chu") or []
    check("hai ten cung khoa '%s': khong loc %s (%s)" % (q, khoa, r), khoa not in r["filters"] and not r["mo_ho"])
    check("hai ten cung khoa '%s': ghi chu '%s (%s)' (%s)" % (q, ten, ma, g), len(g) == 1
          and ("Câu có %s (%s)" % (ten, ma)) in g[0][0] and "chưa tách được" in g[0][0] and g[0][1])
r = tim("nhập kho ncc balakan và ncc moretto line rotor a tháng 8/2026", "TMS")
check("hai NCC + mot line: van loc line, pham vi la line (%s)" % r, r["filters"] == {"lineCode": "RA01"}
      and "toàn line RA01" in r["ghi_chu"][0][0])
r = tim("so sánh line rotor a và line rotor a tháng 8/2026", "TMS")
check("cung mot ten hai lan -> mot ma, khong ghi chu", r == {"filters": {"lineCode": "RA01"}, "mo_ho": []})
check("cau binh thuong khong co khoa ghi_chu", "ghi_chu" not in tim("line rotor a", "TMS"))
r = tim("so sánh line rotor a và main box tháng 8/2026", "TMS")
check("con mo ho -> chi hoi, khong ghi chu", len(r["mo_ho"]) == 5 and "ghi_chu" not in r)
# cau bi cat 500 ky tu
r = tim("sản lượng " + "x " * 300 + "line rotor a", "TMS")
check("ten sau 500 ky tu -> ghi chu cau dai (%s)" % r, any("500 ký tự đầu" in g[0] for g in r.get("ghi_chu") or []))
_app = open(os.path.join(BACKEND, "app", "app.py"), encoding="utf-8").read()
check("app.py chuyen khoa bo cho planner", 'planner_request["_ten_goi_bo"]' in _app)
_i = _app.find('_tg.get("cau_dai")')
check("app.py ghi chu cau dai qua data_notes.mark_note", _i > 0 and "mark_note(*_tgm.GHI_CHU_CAU_DAI)" in _app[_i:_i + 300])

# B07b2: khoa bo (>= 2 ma) -> _merge_ten_goi go ca khoa anh em resolver tu dat; ghi chu theo bo loc CUOI CUNG
data_notes.begin()
plan = {"params": {"factoryCode": "TMS", "lineCode": "CA01"}}
Planner._merge_ten_goi(plan, {"_ten_goi": {}, "_ten_goi_bo": {"lineCode": ["CA01", "MO01"]},
                              "context": {"factoryCode": "TMS"}})
notes = data_notes.snapshot()["notes"]
check("bo lineCode -> go lineCode resolver dat (%s)" % plan["params"], plan["params"] == {"factoryCode": "TMS"})
check("ghi chu theo bo loc cuoi: toan nha may FAC01 (%s)" % notes, len(notes) == 1
      and "Câu có 2 line (CA01, MO01)" in notes[0][0] and "toàn nhà máy FAC01" in notes[0][0])
data_notes.begin()
plan = {"params": {"factoryCode": "TMS", "lineCode": "RA01", "equipmentCode": "TMS-013-0001", "equipment": "x"}}
Planner._merge_ten_goi(plan, {"_ten_goi": {"lineCode": "RA01"},
                              "_ten_goi_bo": {"equipmentCode": ["TMS-013-0001", "TMS-016-0001"]}})
notes = data_notes.snapshot()["notes"]
check("bo may -> go equipmentCode/equipment, giu line", plan["params"] == {"factoryCode": "TMS", "lineCode": "RA01"})
check("ghi chu theo bo loc cuoi: toan line RA01 (%s)" % notes, len(notes) == 1 and "toàn line RA01" in notes[0][0]
      and "2 machines" in notes[0][1])
# E312: Planner no longer recomputes the set key from the sentence; the caller
# passes _ten_goi_bo the way app.py does (tim(...)["bo"]). Same expected result.
data_notes.begin()
plan = {"params": {"factoryCode": "TMS", "lineName": "rotor"}}
Planner._merge_ten_goi(plan, {"_ten_goi_bo": tim("so sánh sản lượng line rotor a và line stator a tháng 8/2026", "TMS").get("bo") or {},
                              "original_input": "so sánh sản lượng line rotor a và line stator a tháng 8/2026",
                              "context": {"factoryCode": "TMS"}})
check("khong _ten_goi_bo -> tinh lai, go lineName (%s)" % plan["params"], plan["params"] == {"factoryCode": "TMS"})
check("tinh lai -> van ghi chu", len(data_notes.snapshot()["notes"]) == 1)
plan = {"params": {"factoryCode": "TMS", "lineCode": "CA01"}}
Planner._merge_ten_goi(plan, {"_ten_goi_bo": {}, "original_input": "line CA01 và line motor",
                              "context": {"factoryCode": "TMS"}})
check("_ten_goi_bo rong (app da tinh) -> khong tinh lai, giu nguyen", plan["params"]["lineCode"] == "CA01")
r = tim("so sánh công đoạn shaft và công đoạn base", "TMS")
check("tieng Anh so nhieu 'processes' (%s)" % r.get("ghi_chu"), "2 processes" in r["ghi_chu"][0][1]
      and "processs" not in r["ghi_chu"][0][1])
check("tim tra khoa bo", r.get("bo") == {"processCode": ["06S1", "10BA"]})
check("cau dai: 'database' sau 500 ky tu khong ghi chu", "ghi_chu" not in tim("x " * 260 + " database", "TMS"))
check("cau dai: ' base ' sau 500 ky tu co ghi chu", tim("x " * 260 + " line base", "TMS").get("cau_dai") is True)
r = tim("sản lượng line rotor a " + "x " * 300, "TMS")
check("cau dai khong co ten o phan cat -> khong ghi chu", r == {"filters": {"lineCode": "RA01"}, "mo_ho": []})
r = tim("tồn kho vật tư main box T695201-PB1-A tháng 8/2026", "TMS")
check("ma go san trong cau -> chon luon (%s)" % r, r["filters"] == {"materialCode": "T695201-PB1-A"}
      and not r["mo_ho"])
r = tim("tồn kho main box t695201-pb1-a tháng 8/2026", "TMS")
check("ma go san chu thuong -> chon luon", r["filters"] == {"materialCode": "T695201-PB1-A"})
r = tim("tồn kho main box T695201-PB1-AX tháng 8/2026", "TMS")
check("ma go dai hon (khong ranh gioi) -> van hoi", len(r["mo_ho"]) == 5)
r = tim("sản lượng SHAFT 06S1 tháng 8/2026", "TMS")
check("ma cong doan go san -> chon cong doan", r["filters"] == {"processCode": "06S1"})
import time  # noqa: E402

for n in (45000, 200000):
    big = ("main box line rotor a " * (n // 22 + 1))[:n]
    t0 = time.time()
    r = tim(big, "TMS")
    dt = time.time() - t0
    check("cau %d ky tu < 0.5 s (%.3f s)" % (n, dt), dt < 0.5)
check("cau dai van tim ten trong 500 ky tu dau", len(r["mo_ho"]) == 5)
r = tim("x " * 300 + "line rotor a", "TMS")
check("ten sau ky tu %d -> bo qua (gioi han)" % tm.MAX_KY_TU, not r["filters"] and not r["mo_ho"])
r = tim("x " * 100 + "line rotor a", "TMS")
check("ten trong 500 ky tu dau -> van khop", r["filters"] == {"lineCode": "RA01"})
r = tim("công đoạn " + "x " * 30 + "SHAFT", "TMS")
check("tu loai o xa (ngoai cua so) khong chon loai", len(r["mo_ho"]) == 2)

# ------------------------------------------------------------------ 10d. reviewer: loc dong THAT, so nguyen ma
r = tim("sản lượng ROTOR BELL tháng 8/2026 TMS", "TMS")
check("ROTOR BELL -> modelCode 10101-R01", r["filters"] == {"modelCode": "10101-R01"})
rs = [{"model": "10101-R01", "qty": 1}, {"model": "10101-R01-BTP", "qty": 2}, {"modelCode": "10101-R01", "qty": 4}]
out = apply_scope_filters([dict(x) for x in rs], dict(r["filters"]))
check("ROTOR BELL khong giu dong 10101-R01-BTP (%s)" % out, out == [rs[0], rs[2]])
r = tim("tồn kho vật tư front flange 4407-C04-F-002 tháng 8/2026 DJVN", "DJVN")
check("front flange go ma 4407-C04-F-002 -> materialCode", r["filters"] == {"materialCode": "4407-C04-F-002"})
rs = [{"material": "4407-C04-F-002", "qty": 1}, {"material": "4407-C04-F-002-P", "qty": 2},
      {"material_code": "4407-c04-f-002 ", "qty": 3}]
out = apply_scope_filters([dict(x) for x in rs], dict(r["filters"]))
check("4407-C04-F-002 khong giu dong -P, van strip/upper (%s)" % out, out == [rs[0], rs[2]])
out = apply_scope_filters([{"partner": "BALA"}, {"partner": "BALAX"}], {"partnerCode": "BALA"})
check("NCC so nguyen ma", out == [{"partner": "BALA"}])
out = apply_scope_filters([{"equipment": "TMS-013-0001"}, {"equipment": "TMS-013-00011"}],
                          {"equipmentCode": "TMS-013-0001"})
check("may so nguyen ma", out == [{"equipment": "TMS-013-0001"}])
out = apply_scope_filters([{"lineCode": "CA01"}, {"lineCode": "CA012"}, {"lineCode": "MO01"}], {"lineCode": "CA01"})
check("line giu luat tien to nhu cu", out == [{"lineCode": "CA01"}, {"lineCode": "CA012"}])
out = apply_scope_filters([{"processCode": "1457"}, {"processCode": "14571"}, {"processCode": "1411"}],
                          {"processCode": "1457"})
check("cong doan giu luat tien to nhu cu", out == [{"processCode": "1457"}, {"processCode": "14571"}])

# tester muc 14: LLM dua TEN vao modelCode -> _merge_ten_goi thay bang ma; ma that thi giu
check("la_ten_cua_ma ROTOR BELL", tm.la_ten_cua_ma("rotor bell", "modelCode", "10101-R01"))
check("la_ten_cua_ma ten danh muc (MOTOR ASS'Y - A)", tm.la_ten_cua_ma("MOTOR ASS'Y - A", "lineCode", "MO01"))
check("la_ten_cua_ma: ma khac khong phai ten", not tm.la_ten_cua_ma("10101-R01-BTP", "modelCode", "10101-R01"))
check("la_ten_cua_ma: sai khoa", not tm.la_ten_cua_ma("rotor bell", "materialCode", "10101-R01"))
for llm in ("ROTOR BELL", "rotor bell"):
    plan = {"params": {"factoryCode": "FAC01", "modelCode": llm}}
    Planner._merge_ten_goi(plan, {"_ten_goi": {"modelCode": "10101-R01"}, "_ten_goi_bo": {}})
    check("LLM modelCode=%r -> 10101-R01 (%s)" % (llm, plan["params"]), plan["params"]["modelCode"] == "10101-R01")
plan = {"params": {"modelCode": "10101-R01-BTP"}}
Planner._merge_ten_goi(plan, {"_ten_goi": {"modelCode": "10101-R01"}, "_ten_goi_bo": {}})
check("ma nguoi dung go (khac ten) -> giu", plan["params"]["modelCode"] == "10101-R01-BTP")
data_notes.begin()
out = apply_scope_filters([{"model": "10101-R01"}, {"model": "X"}], {"modelCode": "ROTOR BELL"})
notes = data_notes.snapshot()["notes"]
check("cot co du lieu, 0 dong khop -> ghi chu (%s)" % notes, out == [] and len(notes) == 1
      and "Không có dòng nào mang mã model ROTOR BELL" in notes[0][0])
data_notes.begin()
apply_scope_filters([{"model": "10101-R01"}], {"modelCode": "10101-R01"})
check("co dong khop -> khong ghi chu", data_notes.snapshot()["notes"] == [])
data_notes.begin()
apply_scope_filters([{"lineCode": "CA01"}], {"lineCode": "ZZ01"})
check("line (khong thuoc so nguyen ma) -> khong them ghi chu moi", data_notes.snapshot()["notes"] == [])

# reviewer (b): nha may cua phien da vao context qua merge_context_with_request -> app.py khong doc phien lan nua
import asyncio  # noqa: E402

from app.planner.context_manager import ContextManager  # noqa: E402

_cm = ContextManager()


async def _saved(session_id):
    return {"factory_code": "DJVN"}


_cm.get_context = _saved
req = asyncio.run(_cm.merge_context_with_request("s1", {"user_input": "line base", "context": {}}))
check("phien DJVN -> context.factoryCode DJVN (%s)" % req.get("context"), req["context"].get("factoryCode") == "DJVN")
req = asyncio.run(_cm.merge_context_with_request("s1", {"user_input": "x", "context": {"factoryCode": "TMS"}}))
check("context gui TMS thang phien", req["context"]["factoryCode"] == "TMS")

# ------------------------------------------------------------------ 11. khoi clarify ten_goi
opts = tim("sản lượng main box tháng 8/2026 TMS", "TMS")["mo_ho"]
resp = {"needs_name": True, "chat_text": "“main box” ứng với 5 mã khác nhau — bạn muốn xem mã nào?\n• ...",
        "name_options": [{"value": o["ma"], "label": tm.nhan_lua_chon(o), "group": o["loai"]} for o in opts]}
bl = build_blocks(resp)
# B106: text (chat_text) + clarify (text_ref)
# B106 sua 3: chat_text nguyen van dung dau, lua chon chat_text chua neu duoc viet them MOT dong
check("text + mot khoi clarify", [b["type"] for b in bl] == ["text", "clarify"]
      and bl[0]["content"].startswith(resp["chat_text"] + "\n• ")
      and all("**%s**" % o["label"] in bl[0]["content"] for o in bl[1]["options"]) and bl[1]["text_ref"] == bl[0]["id"])
bl = bl[1:]
check("chi mot khoi clarify", len(bl) == 1 and bl[0]["type"] == "clarify")
check("field ten_goi", bl[0]["field"] == "ten_goi")
check("question dong dau", bl[0]["question"].startswith("“main box”") and "\n" not in bl[0]["question"])
check("5 lua chon ma — ten", len(bl[0]["options"]) == 5
      and all(o["label"] == "%s — MAIN BOX" % o["value"] for o in bl[0]["options"]))
check("dang khoi giong factoryCode (label/value/group)",
      all(set(o) == {"label", "value", "group"} for o in bl[0]["options"]))
check("answer_kind clarify", answer_kind(resp) == "clarify")
f_bl = [b for b in build_blocks({"needs_factory": True, "chat_text": "Bạn muốn xem dữ liệu nhà máy nào?"})
        if b["type"] == "clarify"]
check("khoi factoryCode khong doi", f_bl[0]["field"] == "factoryCode" and len(f_bl[0]["options"]) == 4)

# ------------------------------------------------------------------ 12. --sinh-alias: on dinh, kiem truoc khi ghi
t = tempfile.mkdtemp(prefix="sun_b07b_")
_orig = (tg.doc_danh_muc, tg.kiem_mo_ho, tg.kiem_db)
try:
    # danh muc / doi chieu kg_node can sun_core: thay bang ham rong (phan kiem hinh dang file van chay that)
    tg.doc_danh_muc = lambda: []
    tg.kiem_mo_ho = lambda rows, toan_bo: []
    tg.kiem_db = lambda rows: []
    y1, y2 = os.path.join(t, "a.yaml"), os.path.join(t, "b.yaml")
    check("sinh lan 1 rc 0", tg.main(["--sinh-alias", CSV, y1]) == 0)
    check("sinh lan 2 rc 0", tg.main(["--sinh-alias", CSV, y2]) == 0)
    b1, b2 = open(y1, "rb").read(), open(y2, "rb").read()
    check("hai lan giong het", b1 == b2)
    check("trung YAML da commit", b1 == open(YAML, "rb").read())
    # dong chua duyet -> khong ghi, YAML cu giu nguyen
    bad = [dict(r) for r in rows]
    bad[0]["dung_sai"] = ""
    c_bad = os.path.join(t, "chua_duyet.csv")
    tg.ghi_csv(bad, c_bad)
    y3 = os.path.join(t, "c.yaml")
    with open(y3, "w", encoding="utf-8") as f:
        f.write("cu\n")
    check("dong chua duyet -> rc 1", tg.main(["--sinh-alias", c_bad, y3]) == 1)
    check("dong chua duyet -> YAML cu giu nguyen", open(y3, encoding="utf-8").read() == "cu\n")
    bad = [dict(r) for r in rows]
    bad[1]["sua_thanh"] = "line motor a"
    tg.ghi_csv(bad, c_bad)
    check("co sua_thanh -> rc 1", tg.main(["--sinh-alias", c_bad, y3]) == 1)
    # --kiem bao loi (danh muc khong khop) -> khong ghi
    tg.kiem_db = lambda rows: ["khong khop: gia"]
    check("--kiem loi -> rc 1", tg.main(["--sinh-alias", CSV, y3]) == 1)
    check("--kiem loi -> khong ghi", open(y3, encoding="utf-8").read() == "cu\n")
    tg.kiem_db = lambda rows: []
    check("file khong co -> rc 1", tg.main(["--sinh-alias", os.path.join(t, "khong.csv"), y3]) == 1)
    # sai hinh dang (thieu cot) bi --kiem chan truoc
    with open(c_bad, "w", encoding="utf-8-sig") as f:
        f.write("stt,ten_goi\n1,abc\n")
    check("tieu de sai -> rc 1", tg.main(["--sinh-alias", c_bad, y3]) == 1)
finally:
    tg.doc_danh_muc, tg.kiem_mo_ho, tg.kiem_db = _orig
    shutil.rmtree(t)

# ------------------------------------------------------------------ 13. bo eval ten goi (chua chay)
with open(os.path.join(BACKEND, "tests", "eval", "cases_tengoi.yaml"), encoding="utf-8") as f:
    ev = yaml.safe_load(f)["cases"]
ids = [c["id"] for c in ev]
check("eval ten goi ~100 cau (%d)" % len(ev), 95 <= len(ev) <= 110)
check("eval id khong trung", len(ids) == len(set(ids)))
check("eval phu du 89 dong dung", {c.get("dong") for c in ev if c.get("dong")} == {int(r["stt"]) for r in dung})

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
