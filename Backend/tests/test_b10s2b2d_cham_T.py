# -*- coding: utf-8 -*-
"""B10s2b2d — bo cham lop T (cases_trakho.yaml) cham DUONG di tra_kho, khong chi chu trong cau tra loi.

  (a) Checker.tra_kho / ky_mo_api tren phan hoi gia: dat that; dat gia kieu T11 (hoi lai nha may co chu
      "production"); thieu intent; nguon khac; entity rong; tu choi ma co bang; ky mo doc kho.
  (b) score_resp cham ca truong ngoai `expect` (truoc B10s2b2d bo qua) + _raw giu intent (cham lai --rescore).
  (c) Cau T01–T03, T09–T11: priority_entity khong keo ve cong cu khac; moc thoi gian ro, T01–T03 ky da dong.
  (d) cases_trakho.yaml hop le; moi ca T co tra_kho (va ky_mo_api neu co) voi gia tri Checker hieu.
  (e) WAREHOUSE_ENTITY cua run_eval khop entity tra_kho trong app/config/tools.yaml.

Chay: python tests/test_b10s2b2d_cham_T.py (tu thu muc Backend). 0 Groq / MES / DB.
"""
import copy
import io
import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests", "eval"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import yaml  # noqa: E402

import run_eval  # noqa: E402
from app.planner import time_expressions  # noqa: E402
from app.planner.domain_registry import get_registry  # noqa: E402

CASES_PATH = os.path.join(BACKEND, "tests", "eval", "cases_trakho.yaml")
TOOLS_PATH = os.path.join(BACKEND, "app", "config", "tools.yaml")
DOI_CAU = ("T01", "T02", "T03", "T09", "T10", "T11")
# Thang dong chac chan luc viet (10/10/2026): 7, 8/2026 (xem dau cases_trakho.yaml)
HET_KY_DONG = "2026-08-31"

fails = 0
cases = 0


def check(name, cond):
    global fails, cases
    cases += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def resp(entity=None, source=None, rows=0, text="", fac="TMS", period=("2026-08-01", "2026-08-31"),
         needs_factory=False, intent=True):
    r = {"decision": {"entity": entity, "filters": {"factoryCode": fac, "from": period[0], "to": period[1]}},
         "planner_result": {"data": [{"shift": "A", "luot": 10 + i} for i in range(rows)]},
         "chat_text": text, "blocks": []}
    if intent:
        r["intent"] = {"intent": "statistic", "source": source} if source is not None else {"intent": "statistic"}
    if needs_factory:
        r["needs_factory"] = True
        r["blocks"] = [{"type": "clarify"}]
    return r


def loi(case, r, ham, gia_tri):
    return getattr(run_eval.Checker(case, r), ham)(gia_tri)


WH = run_eval.WAREHOUSE_ENTITY
CAU_T11_GIA = ("Bạn muốn xem nhà máy nào? Chọn: TMS (production), DJVN (production), FAC01_CLOUD, DJVN1_CLOUD.")


# ------------------------------------------------------------------ (a) Checker tren phan hoi gia
def case_a():
    c = {"id": "X"}
    # tra_kho: co
    check("(a) co: dat that (entity kho, co bang, nguon parser)", loi(c, resp(WH, "llm", rows=3), "tra_kho", "co") == [])
    # vong 2 (LOI tester 1): khong doc duoc intent.source -> khong dat, du entity kho
    check("(a) co: nguon khong co -> khong dat du entity kho", loi(c, resp(WH, None, rows=3), "tra_kho", "co") != [])
    for _it in (None, [], "tra_kho", {}, {"source": ""}, {"source": "  "}, {"source": 3}):
        _r = resp(WH, "llm", rows=3)
        _r["intent"] = _it
        check("(a) co: intent %r -> khong dat" % (_it,), loi(c, _r, "tra_kho", "co") != [])
        _r2 = resp("production", "llm", rows=3)
        _r2["intent"] = _it
        check("(a) so_api: intent %r -> khong dat" % (_it,), loi(c, _r2, "ky_mo_api", "so_api") != [])
    for _s in ("TRA_KHO", " tra_kho ", "Tra_Kho"):
        check("(a) co: nguon %r (tu choi viet khac) -> khong dat" % _s, loi(c, resp(WH, _s, rows=3), "tra_kho", "co") != [])
        check("(a) khong: nguon %r -> loi" % _s, loi(c, resp("production", _s, rows=2), "tra_kho", "khong") != [])
        check("(a) tu_choi: nguon %r -> khong dat" % _s, loi(c, resp(None, _s), "tra_kho", "tu_choi") != [])
    check("(a) ghi_chu: entity kho 0 dong -> khong dat",
          loi(c, resp(WH, "tra_kho_ve_duong_cu", rows=0, text="Kỳ này chưa đóng sổ"), "ky_mo_api", "so_hoac_ghi_chu") != [])
    check("(a) co: san_luong nuot cau -> loi", loi(c, resp("production", "llm", rows=3), "tra_kho", "co") != [])
    check("(a) co: entity rong -> loi", loi(c, resp("", "llm", rows=3), "tra_kho", "co") != [])
    check("(a) co: entity None -> loi", loi(c, resp(None, "llm", rows=3), "tra_kho", "co") != [])
    check("(a) co: thieu decision -> loi", loi(c, {"chat_text": "x"}, "tra_kho", "co") != [])
    check("(a) co: cau tu choi tra_kho -> loi", loi(c, resp(WH, "tra_kho"), "tra_kho", "co") != [])
    check("(a) co: entity gan dung (warehouse_query_x) -> loi",
          loi(c, resp(WH + "_x", "llm", rows=3), "tra_kho", "co") != [])
    # vong 3: danh sach cho phep nguon parser; nguon la / duong ve cu co bang van khong dat
    for _s in ("rule_based", "fallback"):
        check("(a) co: nguon parser %s, co bang -> dat" % _s, loi(c, resp(WH, _s, rows=2), "tra_kho", "co") == [])
    for _s in ("chart", "hoi_sau_ve_duong_cu", "rewriter", "LLM", " llm", "khac_la"):
        check("(a) co: nguon %r co bang -> khong dat" % _s, loi(c, resp(WH, _s, rows=2), "tra_kho", "co") != [])
    # tra_kho: tu_choi
    check("(a) tu_choi: dat that (nguon tra_kho, 0 dong)",
          loi(c, resp(None, "tra_kho", text="Tra cứu kho cần token MES"), "tra_kho", "tu_choi") == [])
    check("(a) tu_choi: dat gia kieu T11 (hoi lai nha may, chu production) -> loi",
          loi(c, resp(None, None, text=CAU_T11_GIA, needs_factory=True, intent=False), "tra_kho", "tu_choi") != [])
    check("(a) tu_choi: thieu intent -> loi", loi(c, resp(None, intent=False, text="x"), "tra_kho", "tu_choi") != [])
    check("(a) tu_choi: intent khong phai dict -> loi",
          loi(c, dict(resp(None, text="x"), intent="tra_kho"), "tra_kho", "tu_choi") != [])
    for src in ("rewriter", "tra_kho_ve_duong_cu", "hoi_sau", "TRA_KHO", "tra_kho ", ""):
        check("(a) tu_choi: nguon %r -> loi" % src, loi(c, resp(None, src, text="x"), "tra_kho", "tu_choi") != [])
    check("(a) tu_choi: nguon tra_kho nhung co bang -> loi",
          loi(c, resp(WH, "tra_kho", rows=2), "tra_kho", "tu_choi") != [])
    check("(a) tu_choi: san_luong 'Chua co du lieu' (T09 B10s2b2c) -> loi",
          loi(c, resp("production", "llm", text="Chưa có dữ liệu"), "tra_kho", "tu_choi") != [])
    # tra_kho: khong
    check("(a) khong: cong cu API -> dat", loi(c, resp("production", "llm", rows=2), "tra_kho", "khong") == [])
    check("(a) khong: hoi lai (khong intent / entity) -> dat",
          loi(c, resp(None, intent=False, needs_factory=True), "tra_kho", "khong") == [])
    check("(a) khong: ve duong cu -> dat",
          loi(c, resp(None, "tra_kho_ve_duong_cu", text="chưa đóng sổ"), "tra_kho", "khong") == [])
    check("(a) khong: doc kho -> loi", loi(c, resp(WH, "llm", rows=2), "tra_kho", "khong") != [])
    check("(a) khong: tu choi tra_kho -> loi", loi(c, resp(None, "tra_kho"), "tra_kho", "khong") != [])
    check("(a) gia tri la -> loi", loi(c, resp(WH, "llm", rows=1), "tra_kho", "co_the") != [])
    # ky_mo_api
    check("(a) so_api: bang API -> dat", loi(c, resp("production", "llm", rows=5), "ky_mo_api", "so_api") == [])
    check("(a) so_api: 0 dong -> loi", loi(c, resp("production", "llm"), "ky_mo_api", "so_api") != [])
    check("(a) so_api: so kho -> loi", loi(c, resp(WH, "llm", rows=5), "ky_mo_api", "so_api") != [])
    check("(a) so_api: entity rong -> loi", loi(c, resp(None, "llm", rows=5), "ky_mo_api", "so_api") != [])
    check("(a) so_api: ghi chu ve duong cu khong du -> loi",
          loi(c, resp(None, "tra_kho_ve_duong_cu", text="Kỳ chưa đóng sổ"), "ky_mo_api", "so_api") != [])
    check("(a) so_hoac_ghi_chu: bang API -> dat",
          loi(c, resp("production", "llm", rows=5), "ky_mo_api", "so_hoac_ghi_chu") == [])
    check("(a) so_hoac_ghi_chu: ve duong cu + chưa đóng sổ -> dat",
          loi(c, resp(None, "tra_kho_ve_duong_cu", text="Kỳ 01-10-2026–31-10-2026 chưa đóng sổ trong kho FAC01"),
              "ky_mo_api", "so_hoac_ghi_chu") == [])
    check("(a) so_hoac_ghi_chu: ve duong cu thieu ghi chu -> loi",
          loi(c, resp(None, "tra_kho_ve_duong_cu", text="Chưa có dữ liệu"), "ky_mo_api", "so_hoac_ghi_chu") != [])
    check("(a) so_hoac_ghi_chu: chu 'chưa đóng sổ' nhung nguon khac -> loi",
          loi(c, resp(None, "rewriter", text="chưa đóng sổ"), "ky_mo_api", "so_hoac_ghi_chu") != [])
    check("(a) so_hoac_ghi_chu: so kho -> loi", loi(c, resp(WH, "llm", rows=5), "ky_mo_api", "so_hoac_ghi_chu") != [])
    check("(a) so_hoac_ghi_chu: 0 dong san_luong (T06 B10s2b2c) -> loi",
          loi(c, resp("loss_time", "llm", text="Kỳ ngày 11/10/2026 chưa đến"), "ky_mo_api", "so_hoac_ghi_chu") != [])
    check("(a) ky_mo_api gia tri la -> loi", loi(c, resp("production", "llm", rows=1), "ky_mo_api", "x") != [])


# ------------------------------------------------------------------ (b) score_resp + _raw
def case_b(by_id):
    t11, t09, t01, t04 = by_id["T11"], by_id["T09"], by_id["T01"], by_id["T04"]
    gia = resp(None, None, text=CAU_T11_GIA, needs_factory=True, intent=False, fac=None)
    check("(b) T11 dat gia (hoi lai nha may co 'production') -> score_resp bao loi", run_eval.score_resp(t11, gia) != [])
    # Chung minh lo cu: bo truong tra_kho thi dung phan hoi do VAN dat -> loi duoc bat la nho truong moi
    t11_cu = {k: v for k, v in t11.items() if k != "tra_kho"}
    check("(b) cung phan hoi, bo truong tra_kho -> dat (lo cu B10s2b2c)", run_eval.score_resp(t11_cu, gia) == [])
    that = resp(None, "tra_kho", fac=None, text="Tra cứu kho chỉ chạy trên bản sao MES production (TMS / DJVN), "
                                                "không chạy cho FAC01_CLOUD.")
    check("(b) T11 tu choi that -> dat (%s)" % run_eval.score_resp(t11, that), run_eval.score_resp(t11, that) == [])
    # B111: T09 (khong token) chan o cua /analyze truoc tra_kho -> mes_login_required, khong con nguon tra_kho
    t09_that = dict(resp(None, None, text="Bạn cần đăng nhập MES để Sun lấy dữ liệu. Vui lòng đăng nhập MES rồi hỏi lại.",
                         intent=False), error="mes_login_required")
    check("(b) T09 can dang nhap MES that -> dat (%s)" % run_eval.score_resp(t09, t09_that),
          run_eval.score_resp(t09, t09_that) == [])
    t09_gia = resp("production", "llm", text="Chưa có dữ liệu, cần đăng nhập MES")
    check("(b) T09 san_luong nuot (chu 'dang nhap MES' trong cau, khong error) -> loi", run_eval.score_resp(t09, t09_gia) != [])
    t09_kho = resp(None, "tra_kho", text="Tra cứu kho cần token MES - đăng nhập MES")
    check("(b) T09 cau tu choi tra_kho cu (khong error mes_login_required) -> loi", run_eval.score_resp(t09, t09_kho) != [])
    t01_that = resp(WH, "llm", rows=3, text="Số FAC01 (TMS) đọc thẳng từ kho")
    check("(b) T01 so kho that -> dat (%s)" % run_eval.score_resp(t01, t01_that),
          run_eval.score_resp(t01, t01_that) == [])
    t01_gia = resp("production", "llm", rows=3)
    errs = run_eval.score_resp(t01, t01_gia)
    check("(b) T01 bang san_luong (B10s2b2c) -> loi (%s)" % errs, errs != [])
    check("(b) loi tra_kho khong bi bao 'kiem tra khong ro'", not any("khong ro" in e for e in errs))
    t04_api = resp("production", "llm", rows=4, period=("2026-10-01", "2026-10-31"))
    check("(b) T04 bang API -> dat", run_eval.score_resp(t04, t04_api) == [])
    check("(b) T04 so kho -> loi", run_eval.score_resp(t04, resp(WH, "llm", rows=4)) != [])
    # --rescore cham tu _raw: phai giu intent, khong thi tu_choi khong bao gio dat lai
    raw = run_eval._raw(that)
    check("(b) _raw giu intent", raw.get("intent") == that["intent"])
    check("(b) cham lai tu _raw = cham goc (T11)", run_eval.score_resp(t11, raw) == run_eval.score_resp(t11, that))
    check("(b) cham lai tu _raw = cham goc (T01)",
          run_eval.score_resp(t01, run_eval._raw(t01_that)) == run_eval.score_resp(t01, t01_that))
    # truong dat ca trong expect -> cham MOT lan, khong nhan doi loi
    dup = copy.deepcopy(t01)
    dup.setdefault("expect", {})["tra_kho"] = "co"
    check("(b) tra_kho trong expect: khong nhan doi loi",
          len(run_eval.score_resp(dup, t01_gia)) == len(run_eval.score_resp(t01, t01_gia)))
    # ca khong co truong lop T (lop A/C): score_resp y nhu cu
    c_cu = {"id": "A99", "question": "x", "expect": {"min_rows": 1}}
    check("(b) ca khong co tra_kho -> khong them loi", run_eval.score_resp(c_cu, resp("production", "llm", rows=1)) == [])


# ------------------------------------------------------------------ (c) cau moi: priority_entity + moc thoi gian
def case_c(by_id):
    reg = get_registry()
    for cid in DOI_CAU:
        q = by_id[cid]["question"]
        check("(c) %s priority_entity None (%r)" % (cid, reg.priority_entity(q)), reg.priority_entity(q) is None)
        p = time_expressions.find(q)
        check("(c) %s co moc thoi gian ro" % cid, bool(p and p.get("from") and p.get("to")))
        if p and cid in ("T01", "T02", "T03"):
            check("(c) %s ky da dong (%s..%s <= %s)" % (cid, p["from"], p["to"], HET_KY_DONG),
                  p["to"] <= HET_KY_DONG)
            want = by_id[cid]["expect"]["period"]
            check("(c) %s ky doc duoc = ky expect" % cid, (p["from"], p["to"]) == (want["from"], want["to"]))
        check("(c) %s khong con cau B10s2b2c bi san_luong nuot" % cid,
              q not in ("Tháng 8/2026 mỗi ca quét bao nhiêu lượt?",
                        "Từ tháng 7/2026 đến tháng 8/2026, mỗi tháng có bao nhiêu lệnh sản xuất ở trạng thái hoàn thành?"))
    # T09–T11 cung cau T01 (chi doi token / nha may) -> select da kiem mot lan dung cho ca bon
    for cid in ("T02", "T09", "T10", "T11"):
        check("(c) %s cung cau T01" % cid, by_id[cid]["question"] == by_id["T01"]["question"])


# ------------------------------------------------------------------ (d) yaml
def case_d(cases_list, by_id):
    with open(CASES_PATH, encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    check("(d) yaml co cases", isinstance(doc, dict) and isinstance(doc.get("cases"), list))
    ids = [c.get("id") for c in cases_list]
    check("(d) id khong trung", len(ids) == len(set(ids)))
    check("(d) du T01..T14", all("T%02d" % i in by_id for i in range(1, 15)))
    for c in cases_list:
        cid = c.get("id")
        check("(d) %s co question" % cid, isinstance(c.get("question"), str) and c["question"].strip() != "")
        check("(d) %s co tra_kho hop le (%r)" % (cid, c.get("tra_kho")), c.get("tra_kho") in ("co", "khong", "tu_choi"))
        if "ky_mo_api" in c:
            check("(d) %s ky_mo_api hop le" % cid, c["ky_mo_api"] in ("so_api", "so_hoac_ghi_chu"))
        if c.get("tra_kho") == "tu_choi":
            check("(d) %s tu_choi ky vong 0 dong" % cid, (c.get("expect") or {}).get("max_rows") == 0)
        ck = run_eval.Checker(c, resp())
        for name in (c.get("expect") or {}):
            check("(d) %s expect.%s la ham Checker" % (cid, name), callable(getattr(ck, name, None)))
    for cid in ("T01", "T02", "T03"):
        check("(d) %s tra_kho co" % cid, by_id[cid]["tra_kho"] == "co")
    for cid in ("T10", "T11"):
        check("(d) %s tra_kho tu_choi" % cid, by_id[cid]["tra_kho"] == "tu_choi")
    # B111: T09 khong token -> khong toi tra_kho (chan o cua /analyze), behavior can_dang_nhap
    check("(d) T09 tra_kho khong + behavior can_dang_nhap + mes_token rong",
          by_id["T09"]["tra_kho"] == "khong" and (by_id["T09"].get("expect") or {}).get("behavior") == "can_dang_nhap"
          and by_id["T09"].get("mes_token") == "")


# ------------------------------------------------------------------ (e) entity khop tools.yaml
def case_e():
    with open(TOOLS_PATH, encoding="utf-8") as f:
        tl = (yaml.safe_load(f) or {}).get("tools") or []
    ent = [t.get("entity") for t in tl if isinstance(t, dict) and t.get("name") == "tra_kho"]
    check("(e) tools.yaml tra_kho entity = %s (%s)" % (run_eval.WAREHOUSE_ENTITY, ent), ent == [run_eval.WAREHOUSE_ENTITY])
    check("(e) khong cong cu khac dung entity kho",
          [t.get("name") for t in tl if isinstance(t, dict) and t.get("entity") == run_eval.WAREHOUSE_ENTITY] == ["tra_kho"])


cases_list = run_eval.load_cases(CASES_PATH)
by_id = {c["id"]: c for c in cases_list}
case_a()
case_b(by_id)
case_c(by_id)
case_d(cases_list, by_id)
case_e()

print("%d/%d ca dung" % (cases - fails, cases))
print("DAT — 0 loi" if not fails else "HONG — %d loi" % fails)
sys.exit(1 if fails else 0)
