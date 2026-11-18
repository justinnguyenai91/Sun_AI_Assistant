# -*- coding: utf-8 -*-
"""Kiem thu doc lap B07b — co tinh pha ten_goi_map / --sinh-alias / khoi clarify ten_goi / ghi chu scope.

Chay:  python tests/test_ten_goi_map_tester.py   (tu thu muc Backend). Khong LLM / MES / DB.
Chi ghi vao thu muc mkdtemp, xoa dung bien do.
"""
import csv
import io
import os
import re
import shutil
import sys
import tempfile
import time
import unicodedata

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import yaml  # noqa: E402

from app.adapters import data_notes  # noqa: E402
from app.dw import ten_goi as tg  # noqa: E402
from app.planner import ten_goi_map as tm  # noqa: E402
from app.planner.planner import Planner  # noqa: E402
from app.planner.scope_filters import apply_scope_filters  # noqa: E402
from app.response_blocks import answer_kind, build_blocks  # noqa: E402

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPO = os.path.abspath(os.path.join(BACKEND, ".."))
CSV = os.path.join(REPO, "docs", "ten-goi", "ung-vien-B07.csv")
YAML = os.path.join(BACKEND, "app", "config", "ten_goi.yaml")
DOC_FE = os.path.join(REPO, "docs", "huong-dan-FE-tich-hop-Sun.md")
APP = os.path.join(BACKEND, "app", "app.py")

fails = 0
cases = 0
KNOWN = []


def check(name, cond, known=False):
    global fails, cases
    cases += 1
    if not cond:
        if known:
            KNOWN.append(name)
            print("BIET", name)
        else:
            fails += 1
            print("SAI ", name)


def tim(q, fac, chon=None):
    return tm.tim_ten_goi(q, fac, chon=chon)


def mh(r):
    return sorted(o["ma"] for o in r["mo_ho"])


def rong(r):
    return r == {"filters": {}, "mo_ho": []}


# ============================================================ 1. cau thuong / tieng Anh / Han khong khop nham
for q in ("báo cáo motor tháng 8", "output of the motor line in August", "magnet", "cover", "the cover letter",
          "database", "press ctrl to continue", "how many shafts last month", "máy motor tháng 8",
          "모터 라인 생산량", "메인 박스 재고", "Rotor balance OK?", "recover base64", "basement cover-up"):
    for fac in ("TMS", "DJVN"):
        r = tim(q, fac)
        # TMS "base"/"shaft" la ten hai loai -> duoc phep hoi; con lai phai rong
        if fac == "TMS" and re.search(r"\b(base|shaft)\b", q, re.I):
            continue
        check("cau thuong '%s' %s khong khop (%s)" % (q, fac, r), rong(r))

# vi kiet: co dau / hoa / NFD / khong dau deu cung ket qua
for q in ("vĩ kiệt", "VĨ KIỆT", "vi kiet", unicodedata.normalize("NFD", "vĩ kiệt")):
    r = tim("nhập kho %s tháng 8/2026" % q, "TMS")
    check("'%s' TMS khong tu loai -> hoi 1398/CTVK (%s)" % (q, mh(r)), mh(r) == ["1398", "CTVK"] and not r["filters"])
check("'công đoạn vĩ kiệt' -> 1398", tim("công đoạn vĩ kiệt", "TMS")["filters"] == {"processCode": "1398"})
check("'nhà cung cấp VĨ KIỆT' -> CTVK", tim("nhà cung cấp VĨ KIỆT", "TMS")["filters"] == {"partnerCode": "CTVK"})
check("NFD 'ncc vĩ kiệt' -> CTVK",
      tim(unicodedata.normalize("NFD", "ncc vĩ kiệt"), "TMS")["filters"] == {"partnerCode": "CTVK"})
check("xuong dong / tab giua tu -> RA01", tim("line\nrotor\ta", "TMS")["filters"] == {"lineCode": "RA01"})
check("ky tu regex trong cau khong vo", tim("line rotor a (x)[*]+?", "TMS")["filters"] == {"lineCode": "RA01"})
check("'line CA010' khong khop", rong(tim("line CA010", "TMS")))
check("'STA01-0401' khong khop STA01-040", rong(tim("STA01-0401", "TMS")))

# ============================================================ 2. hai ten trong mot cau / ten + ma ro rang
r = tim("sản lượng line rotor a máy STA01-010 tháng 8/2026", "TMS")
check("line + may khac khoa -> ca hai (%s)" % r, r["filters"] == {"lineCode": "RA01", "equipmentCode": "TMS-013-0001"})
r = tim("sản lượng line CA01 rotor a tháng 8/2026", "TMS")
check("'line CA01 rotor a' -> CA01, khong hoi (%s)" % r, r["filters"] == {"lineCode": "CA01"} and not r["mo_ho"])
plan = {"params": {"lineCode": "CA01", "lineName": "rotor"}}
Planner._merge_ten_goi(plan, {"_ten_goi": {"lineCode": "RA01"}})
check("ma go thang (resolver) thang ten goi", plan["params"] == {"lineCode": "CA01"})
plan = {"params": None}
Planner._merge_ten_goi(plan, {"_ten_goi": {"materialCode": "TB2236", "partnerCode": None}})
check("params None + ten goi -> tao params, bo gia tri None", plan["params"] == {"materialCode": "TB2236"})
plan = {"params": {"lineName": "rotor"}}
Planner._merge_ten_goi(plan, {"_ten_goi": "RA01"})
check("_ten_goi khong phai dict -> bo qua", plan["params"] == {"lineName": "rotor"})
Planner._merge_ten_goi(None, {"_ten_goi": {"lineCode": "RA01"}})
check("plan None khong vo", True)
# hai ten CUNG khoa -> hai ma khac nhau: setdefault giu ma dau, ma sau mat IM LANG (so sanh 2 may chi ra so 1 may).
# Vong 3 (dieu phoi + luat "khong giau" cua chu SP): la LOI. Chap nhan: hoi lai (mo_ho), loc du ca hai ma, hoac ket qua
# mang them mot khoa canh bao khac rong (vd "ghi_chu") de app noi ra.


def khong_giau(r, codes):
    if r["mo_ho"]:
        return True
    vals = set()
    for v in r["filters"].values():
        vals |= set(v) if isinstance(v, (list, tuple, set)) else {v}
    if set(codes) <= vals:
        return True
    return any(r.get(k) for k in set(r) - {"filters", "mo_ho"})


for q, codes, chon in [("so sánh sản lượng line rotor a và line stator a tháng 8/2026", ("RA01", "SA01"), None),
                       ("so sánh sản lượng STA01-010 và máy magnet bonding số 16 tháng 8/2026",
                        ("TMS-013-0001", "TMS-016-0001"), None),
                       ("so sánh nhập kho ncc balakan và ncc moretto tháng 8/2026", ("BALA", "MRTO"), None),
                       ("so sánh sản lượng CAS01-110 và STA01-040 tháng 8/2026", ("TMS-030-0001", "TMS-021-0001"),
                        ["TMS-030-0001", "TMS-021-0001"])]:
    r = tim(q, "TMS", chon=chon)
    check("hai ten cung khoa '%s' (chon %s) khong duoc mat im lang ma thu hai (%s)" % (q, chon, r), khong_giau(r, codes))

# ============================================================ 3. context.ten_goi FE gui lai: khong tin mu
r = tim("main box", "TMS", chon="G5095-A00-002")
check("chon ma cua nha may khac -> van hoi", len(r["mo_ho"]) == 5 and not r["filters"])
r = tim("main box", "TMS", chon="10106-C04")
check("chon ma co that nhung khong thuoc lua chon -> van hoi", len(r["mo_ho"]) == 5 and not r["filters"])
# vong 3 (dieu phoi): context.ten_goi la DANH SACH ma (FE noi them) -> list mot ma hop le thi chot
r = tim("main box", "TMS", chon=["T695201-PB1-A"])
check("chon dang list -> chot ma", r["filters"] == {"materialCode": "T695201-PB1-A"} and not r["mo_ho"])
r = tim("main box", "TMS", chon=["G5095-A00-002", 7, None])
check("chon list ma la / kieu la -> khong vo, van hoi", len(r["mo_ho"]) == 5)
r = tim("main box", "TMS", chon={"x": 1})
check("chon dang dict -> khong vo, van hoi", len(r["mo_ho"]) == 5)
r = tim("main box", "TMS", chon=" t695201-pb1-a ")
check("chon thuong/khoang trang -> nhan", r["filters"] == {"materialCode": "T695201-PB1-A"})
r = tim("line rotor a", "TMS", chon="MO01")
check("chon khong de len ten khong mo ho", r["filters"] == {"lineCode": "RA01"})
r = tim("báo cáo motor tháng 8", "TMS", chon="MO01")
check("chon khong bien cau thuong thanh bo loc", rong(r))
r = tim("CAS01-110", "DJVN", chon="TMS-030-0001")
check("ten TMS o DJVN + chon ma TMS -> rong", rong(r))

# Hai ten mo ho trong mot cau: FE theo hop dong docs vong 3 (NOI ma vao danh sach context.ten_goi).
# Phai ket thuc sau toi da 3 lan bam, khong hoi lai mai.
for q in ("so sánh sản lượng CAS01-110 và STA01-040 tháng 8/2026", "tồn kho rear cover và main box tháng 8/2026"):
    ctx_chon, rounds, r = [], 0, tim(q, "TMS")
    seen = []
    while r["mo_ho"] and rounds < 4:
        ctx_chon = ctx_chon + [r["mo_ho"][0]["ma"]]
        seen.append(ctx_chon[-1])
        r = tim(q, "TMS", chon=ctx_chon)
        rounds += 1
    check("hai ten mo ho '%s': het hoi sau <=3 lan bam (bam %s, con hoi %s)" % (q, seen, mh(r)), not r["mo_ho"])
    # tester vong 3: het hoi chua du — moi ma da bam phai con trong ket qua (hoac duoc noi ra), khong roi mat
    check("hai ten mo ho '%s': ca %s deu duoc dung (%s)" % (q, seen, r), khong_giau(r, seen))

# ============================================================ 4. nha may
for fac in ("XYZ", "XYZ9", "", None, 123, "tms ", "FAC02"):
    r = tim("line rotor a", fac)
    if str(fac or "").strip().upper() in ("TMS",):
        check("nha may '%r' -> RA01" % fac, r["filters"] == {"lineCode": "RA01"})
    else:
        check("nha may la %r -> rong (%s)" % (fac, r), rong(r))
check("DJVN1_CLOUD dung ten DJVN1", tim("line ass b", "DJVN1_CLOUD")["filters"] == {"lineCode": "ASSB"})
for txt in (None, "", "   ", 12345, ["line rotor a"]):
    try:
        r = tim(txt, "TMS")
        ok = isinstance(r, dict) and "filters" in r
    except Exception as e:  # noqa: BLE001
        ok = False
        r = e
    check("text la %r khong vo (%s)" % (txt, r), ok)

# E138-R2: nha may cho ten goi theo luat mot nguon — args.factory cua LLM truoc, roi nha may phien trong
# context; KHONG doc cau tho (token trung ten nha may khac trong cum doi tuong khong duoc doi pham vi).
# Ten goi phai cung nha may voi ke hoach (planner._merge_ten_goi lay fac tu params.factoryCode roi moi den
# context): neu khac, ten goi tra ma cua nha may nay trong khi du lieu loc theo nha may kia.
src = open(APP, encoding="utf-8").read()
blk = src[src.index("B07b: ten goi chu SP da duyet"):src.index("if _tg and _tg.get(\"mo_ho\")")]
i_res = blk.find("_resolve_turn_factory(tool_plan")
i_ctx = blk.find('_mc.get("factoryCode")')
i_txt = blk.find("_first_factory_code(user_input)")
check("app.py ten goi: nha may luot = args.factory truoc, context sau, khong doc cau tho (res@%d, ctx@%d, cau@%d)" % (i_res, i_ctx, i_txt),
      0 <= i_res < i_ctx and i_txt == -1)
# bang chung o muc ham: cung cau, hai nha may cho ket qua trai nguoc
r_tms, r_dj = tim("sản lượng line base DJVN tháng 8/2026", "FAC01"), tim("sản lượng line base DJVN tháng 8/2026", "DJVN1")
check("(bang chung) 'line base DJVN': FAC01 -> BA00, DJVN1 -> hoi BA01/BA02",
      r_tms["filters"] == {"lineCode": "BA00"} and mh(r_dj) == ["BA01", "BA02"])

# ============================================================ 5. hieu nang: cau dai bat thuong khong treo worker
q = "main box " * 1000
t0 = time.time()
tim(q, "TMS")
dt = time.time() - t0
check("9000 ky tu / 1000 lan lap ten < 3 s (%.2f s)" % dt, dt < 3)

# ============================================================ 6. khoi clarify / answer_kind
resp = {"needs_name": True, "chat_text": "“main box” ứng với 2 mã khác nhau — bạn muốn xem mã nào?\n• a\n• b",
        "name_options": [{"value": "A1", "label": "A1 — X", "group": "vật tư"}, {"value": "", "label": "rong"},
                         "khong-phai-dict", {"value": "B2", "label": None, "group": None}]}
bl = build_blocks(resp)
# B106: khoi text (chat_text nguyen van) dung truoc, clarify tro lai bang text_ref
# B106 sua 3: chat_text nguyen van dung dau, lua chon chat_text chua neu duoc viet them MOT dong
check("needs_name -> text + 1 khoi clarify", [b["type"] for b in bl] == ["text", "clarify"]
      and bl[0]["content"] == resp["chat_text"] + "\n• **A1 — X** · **B2**" and bl[1]["text_ref"] == bl[0]["id"])
bl = bl[1:]
check("needs_name -> dung 1 khoi clarify", len(bl) == 1 and bl[0]["type"] == "clarify" and bl[0]["field"] == "ten_goi")
check("question = dong dau", bl[0]["question"].startswith("“main box”") and "\n" not in bl[0]["question"])
check("bo lua chon rong / khong dict, label rong -> dung value",
      [(o["value"], o["label"]) for o in bl[0]["options"]] == [("A1", "A1 — X"), ("B2", "B2")])
check("moi option co dung khoa label/value/group", all(set(o) == {"label", "value", "group"} for o in bl[0]["options"]))
check("answer_kind needs_name -> clarify", answer_kind(resp) == "clarify")
bl = [b for b in build_blocks({"needs_name": True, "chat_text": "", "name_options": None}) if b["type"] == "clarify"]
check("needs_name khong chu, khong lua chon -> khong vo", bl[0]["field"] == "ten_goi" and bl[0]["options"] == [])

# ============================================================ 7. scope_filters ghi chu
data_notes.begin()
rs = [{"partner": "ctvk", "q": 3}, {"partner": "BALA", "q": 1}]
check("partnerCode khong phan biet hoa thuong", apply_scope_filters(list(rs), {"partnerCode": "CTVK"}) == [rs[0]])
data_notes.begin()
rs = [{"supplier": "CÔNG TY TNHH VĨ KIỆT", "q": 3}]
out = apply_scope_filters(list(rs), {"partnerCode": "CTVK", "factoryCode": "FAC01"})
n = data_notes.snapshot()["notes"]
check("cot ten NCC (khong phai ma) -> giu bang + ghi chu (%s)" % n, out == rs and len(n) == 1 and "CTVK" in n[0][0])
data_notes.begin()
apply_scope_filters([{"material": None, "q": 1}], {"materialCode": "TB2236", "lineCodes": ["CA01", "MO01"]})
n = data_notes.snapshot()["notes"]
check("lineCodes -> pham vi 'toàn line CA01, MO01' (%s)" % n, len(n) == 1 and "toàn line CA01, MO01" in n[0][0])
data_notes.begin()
apply_scope_filters([{"q": 1}], {"materialCode": "TB2236", "partnerCode": "BALA", "factoryCode": "FAC01"})
n = data_notes.snapshot()["notes"]
check("hai khoa khong loc duoc -> hai ghi chu (%d)" % len(n), len(n) == 2)
data_notes.begin()
out = apply_scope_filters(["chuoi", {"q": 1}], {"processCode": "1457", "factoryCode": "DJVN1"})
check("dong khong phai dict khong vo", isinstance(out, list))
data_notes.begin()
apply_scope_filters([{"lineCode": "ARMA"}], {"lineCode": "ARMA", "factoryCode": "DJVN1"})
check("chi lineCode -> khong ghi chu", data_notes.snapshot()["notes"] == [])

# ============================================================ 8. --sinh-alias
with open(CSV, encoding="utf-8-sig", newline="") as f:
    rows = list(csv.DictReader(f))
t = tempfile.mkdtemp(prefix="sun_b07b_tester_")
_orig = (tg.doc_danh_muc, tg.kiem_mo_ho, tg.kiem_db)
try:
    tg.doc_danh_muc = lambda: []
    tg.kiem_mo_ho = lambda rows, toan_bo: []
    tg.kiem_db = lambda rows: []
    d1, d2 = os.path.join(t, "x"), os.path.join(t, "y", "z")
    os.makedirs(d1)
    y1, y2 = os.path.join(d1, "ten_goi.yaml"), os.path.join(d2, "ten_goi.yaml")
    check("sinh vao thu muc chua co -> rc 0", tg.main(["--sinh-alias", CSV, y2]) == 0)
    check("sinh lai -> rc 0", tg.main(["--sinh-alias", CSV, y1]) == 0)
    check("hai thu muc khac nhau, cung byte, trung YAML commit",
          open(y1, "rb").read() == open(y2, "rb").read() == open(YAML, "rb").read())
    check("YAML khong CRLF", b"\r" not in open(y1, "rb").read())
    items = yaml.safe_load(open(y1, encoding="utf-8"))["ten_goi"]
    check("YAML ma deu la chuoi", all(isinstance(i["ma"], str) for i in items))
    cbad, ybad = os.path.join(t, "bad.csv"), os.path.join(t, "bad.yaml")

    def sinh_voi(sua, mo_ta, want_rc):
        bad = [dict(r) for r in rows]
        sua(bad)
        tg.ghi_csv(bad, cbad)
        with open(ybad, "w", encoding="utf-8") as f:
            f.write("cu\n")
        rc = tg.main(["--sinh-alias", cbad, ybad])
        giu = open(ybad, encoding="utf-8").read() == "cu\n"
        check("%s -> rc %d (nhan %d)%s" % (mo_ta, want_rc, rc, "" if want_rc else ""), rc == want_rc)
        if want_rc:
            check("%s -> YAML cu giu nguyen" % mo_ta, giu)

    sinh_voi(lambda b: b[5].__setitem__("dung_sai", ""), "dung_sai trong (dong giua)", 1)
    sinh_voi(lambda b: b[-1].__setitem__("dung_sai", ""), "dung_sai trong (dong cuoi)", 1)
    sinh_voi(lambda b: b[0].__setitem__("dung_sai", "đúng"), "dung_sai 'đúng' co dau", 1)
    sinh_voi(lambda b: b[0].__setitem__("dung_sai", "x"), "dung_sai 'x'", 1)
    sinh_voi(lambda b: b[10].__setitem__("sua_thanh", "abc"), "dong sai co sua_thanh", 1)
    sinh_voi(lambda b: b[0].__setitem__("sua_thanh", "line base a"), "dong dung co sua_thanh", 1)
    sinh_voi(lambda b: b[0].__setitem__("sua_thanh", "   "), "sua_thanh chi khoang trang", 0)
finally:
    tg.doc_danh_muc, tg.kiem_mo_ho, tg.kiem_db = _orig
    shutil.rmtree(t)

# ============================================================ 9. docs FE khop ma
doc = open(DOC_FE, encoding="utf-8").read()
check("docs co field ten_goi", '"field": "ten_goi"' in doc and "| `ten_goi` |" in doc)
m = re.search(r'```json\s*(\{\s*"type": "clarify",\s*"field": "ten_goi".*?)```', doc, re.S)
import json  # noqa: E402

try:
    ex = json.loads(m.group(1)) if m else None
except Exception:  # noqa: BLE001
    ex = None
check("vi du JSON khoi ten_goi doc duoc", isinstance(ex, dict))
if isinstance(ex, dict):
    opts = tim("main box", "TMS")["mo_ho"]
    real = build_blocks({"needs_name": True, "chat_text": "“main box” ứng với %d mã khác nhau — bạn muốn xem mã nào?\nx"
                         % len(opts), "name_options": [{"value": o["ma"], "label": tm.nhan_lua_chon(o),
                                                        "group": o["loai"]} for o in opts]})
    real = next(b for b in real if b["type"] == "clarify")  # B106: khoi text dung truoc
    check("docs: cung bo khoa khoi", set(ex) == set(real))
    check("docs: cung bo khoa option", all(set(o) == set(real["options"][0]) for o in ex["options"]))
    check("docs: cau hoi trung dang that", ex["question"] == real["question"])
    real_opts = {(o["value"], o["label"], o["group"]) for o in real["options"]}
    check("docs: lua chon vi du co that", all((o["value"], o["label"], o["group"]) in real_opts for o in ex["options"]))
check("docs: app.py van dung context.get(\"ten_goi\")", 'chon=context.get("ten_goi")' in src)

# ============================================================ 10. hoi quy cau eval cu: a/b khong bi ten goi dong vao
for name in ("cases_a.yaml", "cases_b.yaml", "cases_c.yaml"):
    d = yaml.safe_load(open(os.path.join(BACKEND, "tests", "eval", name), encoding="utf-8"))
    fac = (d.get("meta") or {}).get("factory") or "TMS"
    for c in d.get("cases") or []:
        q = c.get("question")
        if not isinstance(q, str):
            continue
        r = tim(q, c.get("factory") or fac)
        ok = rong(r) or (r == {"filters": {"lineCode": "CA01"}, "mo_ho": []} and re.search(r"line CA01", q, re.I))
        check("%s %s khong bi ten goi doi (%s)" % (name, c.get("id"), r), ok)

# ============================================================ 11. vong 3: danh sach chon, ma go san, 500 ky tu, 2 nha may
MB = ["T695046-PB1-A", "T695201-PB1-A", "10106-PB1-A", "10109-PB1-A", "10112-PB1-A"]
for chon, want, mo_ta in [(["G5095-A00-002"], None, "list chi ma DJVN"),
                          (["G5095-A00-002", "T695201-PB1-A"], "T695201-PB1-A", "list ma DJVN + ma dung"),
                          (["T695201-PB1-A", "T695201-PB1-A"], "T695201-PB1-A", "ma trung"),
                          (["T695201-PB1-A", "10106-PB1-A"], None, "hai ma cung mot ten -> hoi lai, khong chon bua"),
                          (["X%05d" % i for i in range(100000)] + ["T695201-PB1-A"], "T695201-PB1-A", "list 100k"),
                          ([["T695201-PB1-A"]], None, "list long nhau"), ([True], None, "bool"), ([None, ""], None, "rong"),
                          ("T695201-PB1-A,10106-PB1-A", None, "chuoi co dau phay"),
                          (("T695201-PB1-A",), "T695201-PB1-A", "tuple")]:
    t0 = time.time()
    r = tim("tồn kho main box tháng 8/2026", "TMS", chon=chon)
    dt = time.time() - t0
    if want:
        check("chon %s -> %s (%s)" % (mo_ta, want, r["filters"]), r["filters"] == {"materialCode": want} and not r["mo_ho"])
    else:
        check("chon %s -> van hoi du 5 ma (%s)" % (mo_ta, mh(r)), mh(r) == sorted(MB) and not r["filters"])
    check("chon %s nhanh (%.2f s)" % (mo_ta, dt), dt < 1)
r = tim("công đoạn 1457", "DJVN", chon=[1457])
check("chon so nguyen khong vo", r["filters"] == {"processCode": "1457"})
# ma go san trong cau
check("go san ma trong lua chon -> chot", tim("tồn kho vật tư main box T695201-PB1-A tháng 8/2026", "TMS")["filters"]
      == {"materialCode": "T695201-PB1-A"})
check("go san ma thuong -> chot", tim("main box t695201-pb1-a", "TMS")["filters"] == {"materialCode": "T695201-PB1-A"})
check("go ma dai hon (T695201-PB1-AX) -> khong chot", mh(tim("main box T695201-PB1-AX", "TMS")) == sorted(MB))
check("go hai ma cung ten -> hoi, khong chon bua", mh(tim("main box T695201-PB1-A và 10106-PB1-A", "TMS")) == sorted(MB))
check("go ma may -> chot", tim("CAS01-110 TMS-030-0001", "TMS")["filters"] == {"equipmentCode": "TMS-030-0001"})
check("ma DJVN go trong cau TMS khong chot", mh(tim("main box G5095-A00-002", "TMS")) == sorted(MB))
# 500 ky tu / cua so tu loai 40
t0 = time.time()
tim("main box " * 5000, "TMS")
check("45k ky tu < 0.5 s (%.2f s)" % (time.time() - t0), time.time() - t0 < 0.5)
check("ten nam trong 500 ky tu dau van khop", mh(tim("x" * 480 + " main box", "TMS")) == sorted(MB))
r = tim("sản lượng " + "x " * 260 + "line rotor a", "TMS")
# ten sau ky tu 500 bi bo qua -> so toan nha may ma khong noi. Hiem (cau > 500 ky tu) — BIET, NEN SUA SAU (ghi chu).
check("ten sau ky tu 500 khong bi bo qua im lang (%s)" % r, not rong(r), known=True)
check("tu loai xa hon 40 ky tu khong chon loai", mh(tim("công đoạn " + "a " * 25 + "shaft", "TMS")) == ["06S1", "10101-C02"])
check("tu loai trong 40 ky tu van chon loai", tim("công đoạn   shaft", "TMS")["filters"] == {"processCode": "06S1"})
# hai nha may trong cau: app.py dung _first_factory_code, resolver dung _find_factory — phai cung regex, cung "lay dau"
# B65-7 luot 2: mot cua thuc_the.ten_nha_may_go (thay cho cung regex); E300B:
# semantic_resolver.py da xoa nen chi kiem phia app.py con lai.
_rx = "thuc_the.ten_nha_may_go("
fn = src[src.index("def _first_factory_code"):src.index("def _keep_user_factory")]
check("app._first_factory_code qua mot cua thuc_the.ten_nha_may_go", _rx in fn)
check("app._first_factory_code tra ma DAU TIEN", "return cand" in fn and "for cand in thuc_the.ten_nha_may_go" in fn)
# reviewer B07b2 (b): bo lan doc phien thua — merge_context_with_request da dua factory_code cua phien vao
# context.factoryCode (tests/test_ten_goi_map.py kiem). Kiem con (E138-R2): args.factory > context, KHONG
# doc cau tho, va KHONG con doc phien rieng.
check("app.py ten goi: thu tu args.factory > context, khong doc cau tho (phien da gop vao context)",
      0 <= blk.find("_resolve_turn_factory(tool_plan") < blk.find('_mc.get("factoryCode")')
      and blk.find("_first_factory_code(user_input)") == -1
      and blk.find("context_manager.get_context(session_id)") == -1)

# ============================================================ 12. vong 4: ghi chu hai ten cung khoa phai DUNG voi bo loc that
# Ghi chu noi "so la toan nha may/toan line X" -> bo loc cuoi cung (sau resolver + _merge_ten_goi + DecisionEngine)
# khong duoc con line nao khac X. Resolver tu doc "line CA01" / "line rotor" tu cau nen co the van loc mot line.
import asyncio  # noqa: E402
import logging  # noqa: E402

from app.intent.llm_intent_parser import LLMIntentParser  # noqa: E402
from app.planner import scope_filters as _sf  # noqa: E402
from app.planner.decision_engine import DecisionEngine  # noqa: E402
from app.planner import tool_selector as _ts  # noqa: E402

_kfc = _sf.known_factory_codes
_sf.known_factory_codes = lambda: {"FAC01", "DJVN1", "TMS", "DJVN"}
logging.disable(logging.CRITICAL)
try:
    _ip = LLMIntentParser(enable_llm=False)
    for q, fac in [("so sánh sản lượng line rotor a và line stator a tháng 8/2026", "TMS"),
                   ("so sánh sản lượng line CA01 và line motor tháng 8/2026", "TMS"),
                   ("so sánh sản lượng line CA01 và line rotor a tháng 8/2026", "TMS"),
                   ("so sánh sản lượng line ass b và line arm c tháng 8/2026", "DJVN"),
                   ("so sánh sản lượng máy STA01-010 và máy magnet bonding số 16 tháng 8/2026", "TMS"),
                   ("sản lượng line rotor a, máy STA01-010 và máy magnet bonding số 16 tháng 8/2026", "TMS")]:
        r = tim(q, fac)
        req = {"user_input": q, "original_input": q, "intent": asyncio.run(_ip.parse(q)),
               "context": {"factoryCode": fac}}
        # E312: Planner no longer recomputes the set key; pass it like app.py.
        req["_ten_goi_bo"] = dict(r.get("bo") or {})
        if r["filters"]:
            req["_ten_goi"] = dict(r["filters"])
        # E300B (b): duong song thay SemanticResolver: phieu schema thang 8/2026
        # (dau ra cua LLM) -> to_semantic_plan, roi _merge_ten_goi nhu cu.
        sp = _ts.to_semantic_plan({"kind": "data", "entity": "production", "tool": "san_luong",
                                    "args": {"factory": fac, "from": "2026-08-01", "to": "2026-08-31"}}, q)
        Planner._merge_ten_goi(sp, req)
        fl = DecisionEngine().decide(sp).get("filters") or {}
        notes = [g[0] for g in r.get("ghi_chu") or []]
        m = re.search(r"số là toàn (nhà máy \S+|line (\S+?)),", " ".join(notes))
        if not m:
            check("'%s' co ghi chu pham vi (%s)" % (q, notes), False)
            continue
        line_note = m.group(2)
        lines_plan = {str(fl.get(k)) for k in ("lineCode", "lineName") if fl.get(k)} | set(fl.get("lineCodes") or [])
        want = {line_note} if line_note else set()
        check("'%s': ghi chu '%s' khop bo loc that %s" % (q, m.group(0), lines_plan), lines_plan <= want)
finally:
    _sf.known_factory_codes = _kfc
    logging.disable(logging.NOTSET)
# ban tieng Anh: so nhieu dung chinh ta
for q in ("so sánh công đoạn shaft và công đoạn base", "so sánh ncc balakan và ncc moretto"):
    en = " ".join(g[1] for g in tim(q, "TMS").get("ghi_chu") or [])
    check("ghi chu tieng Anh khong sai chinh ta so nhieu ('%s')" % en, en and "processs" not in en, known=True)
check("ghi chu cau dai khong bat nham tu thuong ('database')",
      not tim("x " * 260 + " database", "TMS").get("ghi_chu"), known=True)
check("cau ngan khong co khoa ghi_chu", "ghi_chu" not in tim("line rotor a", "TMS"))

# ============================================================ 13. B07b2 vong 1: ba line, line + may cung bo, _ten_goi_bo gia
_sf.known_factory_codes = lambda: {"FAC01", "DJVN1", "TMS", "DJVN"}
logging.disable(logging.CRITICAL)
try:
    def _ke_hoach(q, fac, mode="app", bo_gia=None):
        data_notes.begin()
        r = tim(q, fac)
        req = {"user_input": q, "original_input": q, "intent": asyncio.run(_ip.parse(q)), "context": {"factoryCode": fac}}
        if r["filters"]:
            req["_ten_goi"] = dict(r["filters"])
        # E312: Planner no longer recomputes the set key from the sentence, so even
        # the "direct" caller passes _ten_goi_bo the way app.py does. Same expectations.
        req["_ten_goi_bo"] = dict(r.get("bo") or {})
        if bo_gia is not None:
            req["_ten_goi_bo"] = bo_gia
        # E300B (b): duong song thay SemanticResolver: phieu schema thang 8/2026
        # (dau ra cua LLM) -> to_semantic_plan, roi _merge_ten_goi nhu cu.
        sp = _ts.to_semantic_plan({"kind": "data", "entity": "production", "tool": "san_luong",
                                    "args": {"factory": fac, "from": "2026-08-01", "to": "2026-08-31"}}, q)
        Planner._merge_ten_goi(sp, req)
        fl = DecisionEngine().decide(sp).get("filters") or {}
        return r, fl, [n[0] for n in data_notes.snapshot()["notes"]]

    def _line_cua(fl):
        return {str(fl.get(k)) for k in ("lineCode", "lineName") if fl.get(k)} | set(fl.get("lineCodes") or [])

    for q, fac, khoa_bo, mode in [
            ("so sánh sản lượng line rotor a, line stator a và line CA01 tháng 8/2026", "TMS", ["lineCode"], "app"),
            ("so sánh sản lượng line rotor a, line stator a, máy STA01-010 và máy magnet bonding số 16 tháng 8/2026",
             "TMS", ["lineCode", "equipmentCode"], "app"),
            ("so sánh sản lượng line CA01 và line rotor a, máy STA01-010 tháng 8/2026", "TMS", ["lineCode"], "app"),
            ("so sánh sản lượng line CA01 và line motor tháng 8/2026", "TMS", ["lineCode"], "direct"),
            ("so sánh sản lượng line ass b và line arm c tháng 8/2026", "DJVN", ["lineCode"], "app")]:
        r, fl, notes = _ke_hoach(q, fac, mode)
        check("B07b2 '%s' (%s): bo %s (%s)" % (q, mode, khoa_bo, r.get("bo")), sorted(r.get("bo") or {}) == sorted(khoa_bo))
        for k in khoa_bo:
            for kk in tm.KHOA_ANH_EM[k]:
                check("B07b2 '%s': bo loc cuoi khong con %s (%s)" % (q, kk, fl), not fl.get(kk))
        check("B07b2 '%s': moi khoa bo mot ghi chu (%d)" % (q, len(notes)), len(notes) == len(khoa_bo))
        lines = _line_cua(fl)
        for n in notes:
            m = re.search(r"số là toàn (nhà máy \S+|line (.+?)), không riêng", n)
            ok = bool(m) and ((m.group(2) is None and not lines) or (m.group(2) and set(m.group(2).split(", ")) == lines))
            check("B07b2 '%s': pham vi ghi chu khop bo loc that %s (%s)" % (q, lines, n), ok)
        check("B07b2 '%s': factoryCode van con" % q, bool(fl.get("factoryCode")))
    # cau mot ten / khong ten -> khong ghi chu, khong go gi
    r, fl, notes = _ke_hoach("sản lượng line CA01 tháng 8/2026", "TMS")
    check("B07b2 mot line -> giu CA01, khong ghi chu (%s %s)" % (fl.get("lineCode"), notes),
          fl.get("lineCode") == "CA01" and not notes)
    r, fl, notes = _ke_hoach("sản lượng theo line tháng 8/2026", "TMS", "direct")
    check("B07b2 khong ten goi (duong tinh lai) -> khong ghi chu", not notes)
    # _ten_goi_bo do server dat (client khong gui duoc khoa top-level nay). Gia tri la/ khoa la: khong vo; khoa ngoai
    # bang (factoryCode) khong duoc go — B07f: chi nhan khoa trong KHOA_ANH_EM, gia tri list.
    for gia in ("lineCode", ["lineCode"], None, {"lineCode": []}):
        try:
            r, fl, notes = _ke_hoach("sản lượng line CA01 tháng 8/2026", "TMS", bo_gia=gia)
            ok = fl.get("lineCode") == "CA01" and not notes
        except Exception as e:  # noqa: BLE001
            ok, fl = False, e
        check("B07b2 _ten_goi_bo kieu la %r -> khong vo, khong go (%s)" % (gia, fl), ok)
    r, fl, notes = _ke_hoach("sản lượng line CA01 tháng 8/2026", "TMS", bo_gia={"factoryCode": ["X", "Y"]})
    check("B07b2 _ten_goi_bo khoa ngoai bang (factoryCode) khong duoc go factoryCode (%s)" % fl,
          bool(fl.get("factoryCode")))
    # hai line ma ca hai deu la MA go thang (khong ten goi): truoc B07b da chi loc CA01 (sun/job cung vay); B07f da sua
    r, fl, notes = _ke_hoach("so sánh sản lượng line CA01 và line MO01 tháng 8/2026", "TMS")
    check("B07b2 'line CA01 và line MO01' khong mat im lang MO01 (%s %s)" % (fl, notes),
          not fl.get("lineCode") or notes)
finally:
    _sf.known_factory_codes = _kfc
    logging.disable(logging.NOTSET)

# ============================================================ 14. reviewer B07b2: ma vat tu/NCC/model/may so NGUYEN ma
for fk, col, vals, want, keep in [
        ("materialCode", "material", ["4407-C04-F-002", "4407-C04-F-002-P"], " 4407-c04-f-002 ", ["4407-C04-F-002"]),
        ("modelCode", "model", ["10101-R01", "10101-R01-BTP"], "10101-r01", ["10101-R01"]),
        ("modelCode", "model", ["10101-R01", "10101-R01-BTP"], "10101-R01-BTP", ["10101-R01-BTP"]),
        ("partnerCode", "partner", ["CTVK", "CTVK2"], "ctvk", ["CTVK"]),
        ("equipmentCode", "equipment", [{"code": "TMS-016-0001"}, {"code": "TMS-016-00011"}], "tms-016-0001",
         [{"code": "TMS-016-0001"}]),
        ("lineCode", "lineCode", ["ARMA", "ARMA2", "ARMB"], "arma", ["ARMA", "ARMA2"]),
        ("processCode", "processCode", ["1457", "14571", "1411"], "1457", ["1457", "14571"])]:
    data_notes.begin()
    out = apply_scope_filters([{col: v, "q": i} for i, v in enumerate(vals)], {fk: want})
    check("reviewer %s %r -> %s (nhan %s)" % (fk, want, keep, [r[col] for r in out]), [r[col] for r in out] == keep)
data_notes.begin()
out = apply_scope_filters([{"material": " 4407-c04-f-002 "}, {"material": "4407-C04-F-002-P"}], {"materialCode": "4407-C04-F-002"})
check("reviewer o du lieu co khoang trang / chu thuong van khop nguyen ma", len(out) == 1)

# Duong tool-schema: LLM dua model la TEN ("ROTOR BELL") du ten goi da biet ma 10101-R01. setdefault giu ten cua LLM ->
# loc nguyen ma "ROTOR BELL" tren cot model -> bang RONG, khong ghi chu ("khong co du lieu" la sai).
_P = Planner(None, None, None)
_rows = [{"model": "10101-R01", "lineCode": "RA01", "totalActualQty": 10},
         {"model": "10101-R01-BTP", "lineCode": "RA01", "totalActualQty": 5}]
logging.disable(logging.CRITICAL)
try:
    for q, m_llm in [("sản lượng ROTOR BELL tháng 8/2026", "ROTOR BELL"), ("sản lượng model rotor bell tháng 8/2026", "rotor bell"),
                     ("sản lượng ROTOR BELL tháng 8/2026", None)]:
        r = tim(q, "TMS")
        args = {"factory": "FAC01", "from": "2026-08-01", "to": "2026-08-31"}
        if m_llm:
            args["model"] = m_llm
        req = {"_tool_plan": {"kind": "data", "entity": "production", "tool": "san_luong", "args": args},
               "context": {"factoryCode": "TMS"}, "user_input": q, "original_input": q,
               "_ten_goi": dict(r["filters"]), "_ten_goi_bo": dict(r.get("bo") or {})}
        data_notes.begin()
        f = dict(DecisionEngine().decide(_P._semantic_phase(req)).get("filters") or {})
        out = apply_scope_filters([dict(x) for x in _rows], f)
        notes = data_notes.snapshot()["notes"]
        check("schema: LLM model=%r, ten goi 10101-R01 -> bang khong rong im lang (modelCode=%r, %d dong, ghi chu %s)"
              % (m_llm, f.get("modelCode"), len(out), notes), len(out) == 1 or bool(notes))
finally:
    logging.disable(logging.NOTSET)

print("%d/%d ca dung" % (cases - fails - len(KNOWN), cases))
if KNOWN:
    print("BIET %d (khong tinh HONG)" % len(KNOWN))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
