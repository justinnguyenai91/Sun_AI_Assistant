# -*- coding: utf-8 -*-
"""B10s2b2d — sun-tester: pha bo cham lop T bang phan hoi gia + doc yaml (0 Groq / MES / DB / file that).

  (1) Phan hoi gia khong duoc dat nham: nguon khac, intent thieu/null, entity sai, tu_choi kem dong,
      chu "tra_kho" chi nam trong text, ky_mo_api lan dong kho, --rescore tren _raw cu khong co intent.
  (2) Moc thoi gian trong cases_trakho.yaml: T01-T03 ky da dong; T04-T06, T13-T14 ky mo (so voi hom nay VN).
Chay: python tests/test_b10s2b2d_tester.py (tu thu muc Backend).
"""
import io
import json
import os
import shutil
import sys
import tempfile

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests", "eval"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import run_eval  # noqa: E402
from app.planner import time_expressions  # noqa: E402

import datetime as _dt
from app.dw import gio_vn as _gio_vn

# Fixed clock shared with the product (gio_vn): October 2026 stays the
# open period whatever the real run date is, so T04/T05/T06/T13/T14 keep
# their open-period meaning and T01-T03 keep their closed-period meaning.
_FIXED_NOW = _dt.datetime(2026, 10, 31, 10, 0, tzinfo=_gio_vn.VN)
_ORIG_BAY_GIO = _gio_vn.bay_gio
_gio_vn.bay_gio = lambda now=None: _ORIG_BAY_GIO(now if now is not None else _FIXED_NOW)

WH = run_eval.WAREHOUSE_ENTITY
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def mk(entity, source=None, rows=0, text="", intent="dict"):
    r = {"decision": {"entity": entity, "filters": {}}, "chat_text": text, "blocks": [],
         "planner_result": {"data": [{"a": i} for i in range(rows)]}}
    if intent == "dict":
        r["intent"] = {"intent": "statistic", "source": source}
    elif intent == "null":
        r["intent"] = None
    elif intent == "list":
        r["intent"] = ["tra_kho"]
    elif intent == "no_source":
        r["intent"] = {"intent": "statistic"}
    return r                                         # intent="missing": khong co khoa


def sc(case, r):
    return run_eval.score_resp(dict({"id": "X"}, **case), r)


CO = {"tra_kho": "co"}
TC = {"tra_kho": "tu_choi"}
KH = {"tra_kho": "khong"}
SA = {"ky_mo_api": "so_api"}
SG = {"ky_mo_api": "so_hoac_ghi_chu"}

# --- tra_kho: co ------------------------------------------------------------
check("co: that dat", sc(CO, mk(WH, "llm", 3)) == [])
check("co: nguon 'tra_kho' (tu choi) + entity kho -> loi", sc(CO, mk(WH, "tra_kho", 0)) != [])
check("co: entity san_luong -> loi", sc(CO, mk("production", "llm", 3)) != [])
for it in ("null", "missing", "list", "no_source"):
    check("co: intent %s -> khong dat" % it, sc(CO, mk(WH, "llm", 3, intent=it)) != [])
check("co: chu tra_kho chi trong text -> loi", sc(CO, mk("production", "llm", 3, text="tra_kho warehouse_query")) != [])

# --- tra_kho: tu_choi -------------------------------------------------------
check("tu_choi: that dat", sc(TC, mk(None, "tra_kho", 0, "can token MES")) == [])
check("tu_choi: chu tra_kho chi trong text -> loi", sc(TC, mk(None, "llm", 0, "tra_kho tu choi", intent="no_source")) != [])
check("tu_choi: chu tra_kho trong text, intent null -> loi", sc(TC, mk(None, None, 0, "tra_kho", intent="null")) != [])
check("tu_choi: intent thieu -> loi", sc(TC, mk(None, 0, 0, "x", intent="missing")) != [])
check("tu_choi: nguon khac -> loi", sc(TC, mk(None, "rewriter", 0)) != [])
check("tu_choi: nguon tra_kho + 1 dong -> loi", sc(TC, mk(None, "tra_kho", 1)) != [])
check("tu_choi: so dong lon -> loi", sc(TC, mk(WH, "tra_kho", 50)) != [])
check("tu_choi: planner_result thieu + nguon tra_kho -> dat", sc(TC, dict(mk(None, "tra_kho"), planner_result=None)) == [])
check("tu_choi: data khong phai list -> khong sap", isinstance(sc(TC, dict(mk(None, "tra_kho"), planner_result={"data": None})), list))

# --- tra_kho: khong ---------------------------------------------------------
check("khong: entity kho -> loi", sc(KH, mk(WH, "llm", 2)) != [])
check("khong: nguon tra_kho -> loi", sc(KH, mk(None, "tra_kho")) != [])
check("khong: API dat", sc(KH, mk("production", "llm", 2)) == [])

# --- ky_mo_api --------------------------------------------------------------
check("so_api: that dat", sc(SA, mk("production", "llm", 4)) == [])
check("so_api: dong kho lan vao -> loi", sc(SA, mk(WH, "llm", 4)) != [])
check("so_api: entity kho + nguon ve_duong_cu -> loi", sc(SA, mk(WH, "tra_kho_ve_duong_cu", 4)) != [])
check("so_api: intent null -> khong dat", sc(SA, mk("production", None, 4, intent="null")) != [])
check("so_api: intent thieu -> khong dat", sc(SA, mk("production", None, 4, intent="missing")) != [])
check("so_hoac_ghi_chu: ghi chu that (0 dong) dat",
      sc(SG, mk(None, "tra_kho_ve_duong_cu", 0, "Kỳ này chưa đóng sổ")) == [])
check("so_hoac_ghi_chu: ghi chu + dong kho lan vao (entity kho) -> loi",
      sc(SG, mk(WH, "tra_kho_ve_duong_cu", 5, "Kỳ này chưa đóng sổ")) != [])
check("so_hoac_ghi_chu: ghi chu + dong kho (entity kho, nguon khac) -> loi",
      sc(SG, mk(WH, "llm", 5, "chưa đóng sổ")) != [])
check("so_hoac_ghi_chu: chu 'chưa đóng sổ' nhung nguon khac, 0 dong -> loi",
      sc(SG, mk(None, "llm", 0, "chưa đóng sổ")) != [])
check("so_hoac_ghi_chu: so kho thuan -> loi", sc(SG, mk(WH, "llm", 5)) != [])
check("so_hoac_ghi_chu: tu choi tra_kho -> loi", sc(SG, mk(None, "tra_kho", 0, "chưa đóng sổ")) != [])
check("so_hoac_ghi_chu: gia tri la -> loi", run_eval.Checker({"id": "X"}, mk("production", "llm", 1)).ky_mo_api("la") != [])

# --- --rescore tren _raw cu (khong intent) ---------------------------------------
raw_cu = run_eval._raw(dict(mk(None, "tra_kho", 0, "can token MES"), needs_factory=False))
raw_cu.pop("intent", None)                           # bao cao truoc B10s2b2d khong luu intent
check("rescore: raw cu khong intent, tu_choi -> khong dat", sc(TC, raw_cu) != [])
raw_cu2 = run_eval._raw(mk(WH, "llm", 3))
raw_cu2.pop("intent", None)
check("rescore: raw cu khong intent, tra_kho co -> khong dat", sc(CO, raw_cu2) != [])
check("_raw moi giu intent", run_eval._raw(mk(WH, "llm", 1)).get("intent") == {"intent": "statistic", "source": "llm"})

tmp = tempfile.mkdtemp()
try:
    old_dir = run_eval.REPORT_DIR
    run_eval.REPORT_DIR = tmp
    case = {"id": "T09", "question": "q", "factory": "TMS", "tra_kho": "tu_choi",
            "expect": {"behavior": "abstain", "max_rows": 0, "text_contains_any": ["token MES"]}}
    rep = os.path.join(tmp, "cu.json")
    with open(rep, "w", encoding="utf-8") as f:
        json.dump({"results": [{"id": "T09", "ok": True, "errors": [], "raw": raw_cu}]}, f)
    rc = run_eval.rescore(rep, [case], [])
    out = [x for x in os.listdir(tmp) if x.endswith(".json") and "rescore" in x]
    ok_moi = None
    for x in out:
        with open(os.path.join(tmp, x), encoding="utf-8") as f:
            res = json.load(f).get("results") or []
        ok_moi = [r.get("ok") for r in res if r.get("id") == "T09"]
    check("rescore that: T09 raw cu khong intent khong duoc ok=True (%s)" % ok_moi, ok_moi == [False])
finally:
    run_eval.REPORT_DIR = old_dir
    shutil.rmtree(tmp, ignore_errors=True)

# --- (1b) vong 2: duong ve cu (app.py:1911 _tra_loi_bang_cu) lay decision.entity = last_entity cua phien ---
# Luot truoc la tra kho thanh cong -> last_entity = warehouse_query; luot nay ve duong cu, 0 dong, nguon *_ve_duong_cu/rewriter.
for _s in ("tra_kho_ve_duong_cu", "hoi_sau_ve_duong_cu", "rewriter"):
    check("co: duong ve cu nguon %s, entity kho ke thua, 0 dong -> KHONG dat" % _s,
          run_eval.Checker({"id": "X"}, mk(WH, _s, rows=0, text="Kỳ này chưa đóng sổ")).tra_kho("co") != [])
check("co: entity kho, nguon llm, 0 dong -> KHONG dat",
      run_eval.Checker({"id": "X"}, mk(WH, "llm", rows=0)).tra_kho("co") != [])

# --- (2) moc thoi gian yaml -------------------------------------------------
cases = {c["id"]: c for c in run_eval.load_cases(os.path.join(BACKEND, "tests", "eval", "cases_trakho.yaml"))}
today = (time_expressions.find("hôm nay") or {}).get("from")
check("hom nay doc duoc (%s)" % today, bool(today))
dau_thang = (today or "9999-99-99")[:8] + "01"
for cid in ("T01", "T02", "T03"):
    p = time_expressions.find(cases[cid]["question"]) or {}
    check("%s co moc, ky dong (to %s < %s)" % (cid, p.get("to"), dau_thang), bool(p.get("to")) and p["to"] < dau_thang)
    check("%s tu thang 2026-07..08" % cid, p.get("from", "") >= "2026-07-01" and p.get("to", "") <= "2026-08-31")
for cid in ("T04", "T05", "T06", "T13", "T14"):
    p = time_expressions.find(cases[cid]["question"]) or {}
    check("%s co moc, ky mo (to %s >= %s)" % (cid, p.get("to"), dau_thang), bool(p.get("to")) and p["to"] >= dau_thang)
check("T05 vat qua moc (from < dau thang <= to)",
      (time_expressions.find(cases["T05"]["question"]) or {}).get("from", "z") < dau_thang)
check("T07 khong co moc (hoi lai ky)", time_expressions.find(cases["T07"]["question"]) is None)
check("T08 co moc nhung factory null", cases["T08"]["factory"] is None
      and time_expressions.find(cases["T08"]["question"]) is not None)
for cid in ("T01", "T02", "T03", "T09", "T10", "T11"):
    check("%s cau co tien to tra kho" % cid, cases[cid]["question"].startswith("Tra trong kho dữ liệu:"))
check("T02 nha may DJVN != T01 TMS", cases["T01"]["factory"] == "TMS" and cases["T02"]["factory"] == "DJVN")
check("T09 khong token, T10 token sai", not cases["T09"].get("can_token") and cases["T10"].get("mes_token"))

print("%d/%d ca dung" % (total - fails, total))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
