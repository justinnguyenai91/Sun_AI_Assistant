# -*- coding: utf-8 -*-
"""B109 — tieu de cot bang tren giao dien lay tu columns.NHAN (mot nguon nhan), khong tu bang nhan FE.

Gốc: BAI 56 v5 doi khoa planner_result.data sang khoa ky thuat (grToWH, closingQty...); FE ve bang tu
planner_result.data va tu dat tieu de bang columnI18n (terms.*.json) -> nguoi dung thay "Gr To WH".
Sua: /analyze gan planner_result.column_labels = columns.nhan_cot(data, ngon ngu luot) o cua ra duy nhat
(app._analyze_chinh); FE (columnTitle.chooseColumnTitle) dung nhan nay TRUOC, chi roi ve columnI18n khi khoa khong co nhan.

  A. columns.nhan_cot: MOI khoa NHAN (+ nhan rieng theo bang, + khoa phai sinh moi hau to) x vi/en/ko == columns.nhan;
     khoa khong nhan vang mat; rows rong / rac -> {}; en/ko khong roi ve nhan vi (cach lach 2).
  B. Dau-cuoi /analyze (0 Groq, 0 MES, DB tat; khung gia cua test_dinh_tuyen_chung): MOI view cua probe BAI 56 v5
     (views / supply / oee / kho) + bang phai sinh + bang rong x vi/en/ko -> column_labels == nhan(khoa, lg) cho moi
     khoa co nhan, va trung nhan cua khoi table. Cau chat "nhập xuất tồn kho tháng 8/2026" -> "Nhập kho"/"Tồn cuối kỳ"
     (en / ko tuong ung).
  C. FE: node --test src/utils/columnTitle.test.mjs voi bang nhan THAT sinh tu columns.NHAN (moi khoa x 3 ngon ngu);
     kiem tinh: moi tieu de cot / CSV trong MessageBubble di qua nhan backend, moi tin bang dung lai bang cu mang
     columnLabels (khong roi nhan khi an / sap xep / nhom).

Chay: ../.venv/bin/python tests/test_b109_nhan_cot.py (tu Backend/)
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import copy
import json
import logging
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
FE = os.path.abspath(os.path.join(BACKEND, "..", "Frontend"))
PROBE = os.path.join(HERE, "_bai56v5_bat_bien.py")

# Khung /analyze gia (Groq / planner / Redis / MES) cua test_dinh_tuyen_chung (cung cach test_bai56_v5)
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:SRC.index("logging.disable(logging.NOTSET)")], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102

install = NS["install"]
restore = NS["restore"]
TestClient = NS["TestClient"]
appmod = NS["appmod"]
Planner = NS["Planner"]
Groq = NS["Groq"]
Ctx = NS["Ctx"]
FC = NS["FC"]
fs = NS["fs"]  # _fake_selector: ticket builders (named / data)

from app import columns  # noqa: E402

LG = ("vi", "en", "ko")
fails = total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name, "->", repr(got)[:500] if got is not None else "")


def mong(rows, lg):
    """Nhan mong doi: sinh tu columns.nhan cho moi khoa co nhan (khong bang tay)."""
    out = {}
    for r in rows:
        if isinstance(r, dict):
            for k in r:
                if k not in out and columns.co_nhan(k):
                    out[k] = columns.nhan(k, lg)
    return out


# ============================================================================ A. columns.nhan_cot
TAT_CA = sorted(set(columns.NHAN) | {k for b in columns.NHAN_THEO_BANG.values() for k in b})
PHAI_SINH = [columns.khoa_phai_sinh(k, h) for k in sorted(columns.NHAN) for h in columns.HAU_TO]
for lg in LG:
    row = {k: 1 for k in TAT_CA + PHAI_SINH}
    row["khoa_khong_nhan_b109"] = 1
    row["khoa_khong_nhan__gop"] = 1   # hau to that, goc khong nhan
    row["grToWH__la"] = 1             # goc co nhan, hau to la
    got = columns.nhan_cot([row], lg)
    sai = [k for k in TAT_CA + PHAI_SINH if got.get(k) != columns.nhan(k, lg)]
    check("A1 %s moi khoa NHAN + phai sinh co nhan == columns.nhan (%d khoa)" % (lg, len(TAT_CA + PHAI_SINH)),
          not sai, sai[:10])
    check("A2 %s khoa khong nhan vang mat" % lg,
          not ({"khoa_khong_nhan_b109", "khoa_khong_nhan__gop", "grToWH__la"} & set(got)), got.get("grToWH__la"))
    check("A3 %s nhan khong bao gio la chinh khoa ky thuat (tru khi NHAN dat vay)" % lg,
          not [k for k, v in got.items() if v == k and not any(v == x for x in (columns.NHAN.get(k) or {}).values())])
    if lg != "vi":
        # cach lach 2: nhan dung vi nhung en/ko roi ve vi (hay ve khoa tho)
        roi = [k for k in columns.NHAN if columns.NHAN[k][lg] != columns.NHAN[k]["vi"] and got[k] == columns.NHAN[k]["vi"]]
        check("A4 %s khong roi ve nhan vi" % lg, not roi, roi[:10])
for bad in (None, [], "x", 5, [None, "x", 3], {"grToWH": 1}):
    check("A5 dau vao rong / rac %r -> {}" % (bad,), columns.nhan_cot(bad, "vi") == {}, columns.nhan_cot(bad, "vi"))
check("A6 nhieu dong, khoa chi o dong sau van co nhan",
      columns.nhan_cot([{"grToWH": 1}, "rac", {"closingQty": 2}], "ko") == {"grToWH": "창고 입고", "closingQty": "기말 재고"})
check("A7 locale la -> cung luat columns.nhan (khung_tra_loi.ngon_ngu)",
      columns.nhan_cot([{"grToWH": 1}], "fr") == {"grToWH": columns.nhan("grToWH", "fr")})
# cach lach 1: khoa moi them vao NHAN -> nhan_cot co ngay (khong danh sach thu hai)
columns.NHAN["khoa_moi_b109"] = {"vi": "Cột mới", "en": "New col", "ko": "새 열"}
try:
    check("A8 khoa moi them vao NHAN -> co nhan ngay ca 3 ngon ngu",
          [columns.nhan_cot([{"khoa_moi_b109": 1}], lg).get("khoa_moi_b109") for lg in LG] == ["Cột mới", "New col", "새 열"])
finally:
    columns.NHAN.pop("khoa_moi_b109", None)


# ============================================================================ B. dau-cuoi /analyze
def chay_probe():
    r = subprocess.run([sys.executable, PROBE, BACKEND], capture_output=True, timeout=600, cwd=BACKEND,
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    out = r.stdout.decode("utf-8", "replace")
    i = out.find("KQ=")
    if r.returncode != 0 or i < 0:
        return None, out[-2000:] + r.stderr.decode("utf-8", "replace")[-2000:]
    return json.loads(out[i + 3:])["kq"], ""


kq, log = chay_probe()
check("B0 probe BAI 56 v5 chay duoc", kq is not None, log)
VIEWS = {k: v["rows"] for k, v in (kq or {}).items() if not k.startswith("_") and v.get("rows")}
check("B0b probe co du view (views / supply / oee)", len(VIEWS) >= 15, sorted(VIEWS))
VIEWS["phai_sinh"] = [{"lineCode": "L1", "plan_attainment_percent__gop": 90.0, "totalActualQty__tong": 5,
                       "oee_pct__min": 1.0, "oee_pct__max": 2.0, "cot_la_b109": "x"}]
VIEWS["san_luong_api"] = [{"line": "L1", "totalPlanQty": 10, "totalActualQty": 8, "Tỷ lệ đạt": "80%"}]

_ROWS = {"v": []}
KY_HOI = ("2026-08-01", "2026-08-31")


class PlannerGia(Planner):
    @staticmethod
    async def execute(request):
        Planner.requests.append(request)
        dec = {"entity": "stock", "action": "list", "group_by": None, "order_by": None, "limit": None,
               "metrics": None, "template_id": "supply.stock.default", "adapter": "supply", "viz": "table",
               "filters": {"factoryCode": "TMS", "from": KY_HOI[0], "to": KY_HOI[1]}}
        rows = copy.deepcopy(_ROWS["v"])
        return {"data": rows, "count": len(rows), "_execution_plan": dec, "_semantic_plan": None}


def hoi(client, text, sid, lg, khung=True):
    # E633: the selector plan a correct LLM returns for the typed question is
    # a real ticket with the period frame (KY[lg], built by fs.named from the
    # exact words of CAU[lg]). The old frameless plan converted to a ticket
    # with thoi_gian khong_co, so /analyze asked the period back (E312) and
    # never reached the planner (column_labels None). khung=False keeps that
    # old plan for the B9 reverse case.
    if khung:
        Groq.plan = fs.data("san_luong", {"factory": "TMS"}, period=KY[lg])
    else:
        Groq.plan = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}
    for k in [k for k in FC.store if k.startswith("toolsel:") or k.startswith("session:")]:
        FC.store.pop(k, None)
    Ctx.saved = {}
    Planner.requests = []
    r = goi_analyze(client, "/analyze", json={"input": text, "context": {"locale": lg, "session_id": sid, "factoryCode": "TMS",
                                                                    "user_id": "nguoi-thu-b109",
                                                                    # B111: khong token = can dang nhap MES
                                                                    "mesToken": "token-test-b109-gia"}},
                    headers={"Authorization": "Bearer " + NS["API_KEY"]})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}


# cau du dau hieu ngon ngu (locale_detect) -> luot dung ngon ngu
CAU = {"vi": "nhập xuất tồn kho tháng 8/2026 TMS",
       "en": "show me the stock in and out report of TMS for August 2026",
       "ko": "2026년 8월 TMS 재고 입출고 현황"}
NHAP_TON = {"vi": ("Nhập kho", "Tồn cuối kỳ"), "en": ("Received to warehouse", "Closing stock"),
            "ko": ("창고 입고", "기말 재고")}

# Period frame per locale, from the exact words of CAU[lg] (prompt rule:
# time frames copy words from the question, never numbers).
KY = {"vi": fs.named("tháng 8/2026", month="tháng 8", year="2026"),
      "en": fs.named("August 2026", month="August", year="2026"),
      "ko": fs.named("2026\ub144 8\uc6d4", month="8\uc6d4", year="2026")}

logging.disable(logging.CRITICAL)
install()
_goc_planner = appmod.planner
try:
    client = TestClient(appmod.app, raise_server_exceptions=False)
    appmod.planner = PlannerGia

    # B1: cau chat nhap xuat ton -> nhan
    # E633: the probe's real stock-movement table is supply.inout_dw
    # (_view_inout_dw -> _inout_table, the same API columns as
    # _view_inout_api). supply.inout_api runs view="stock" (E312: the report
    # is picked from fixed_params.view only), so its rows are stock rows
    # with no grToWH / closingQty and cannot carry the B1 expectation.
    _ROWS["v"] = VIEWS.get("supply.inout_dw") or []
    check("B1a probe co bang nhap xuat ton (grToWH / closingQty)",
          any("grToWH" in r and "closingQty" in r for r in _ROWS["v"]), _ROWS["v"][:1])
    for lg in LG:
        code, b = hoi(client, CAU[lg], "b109-nxt-" + lg, lg)
        pr = b.get("planner_result") or {}
        cl = pr.get("column_labels")
        check("B1 %s /analyze nhap xuat ton -> 200, co column_labels" % lg, code == 200 and isinstance(cl, dict),
              (code, str(b)[:300]))
        cl = cl or {}
        check("B2 %s nhan Nhap kho / Ton cuoi ky dung ngon ngu" % lg,
              (cl.get("grToWH"), cl.get("closingQty")) == NHAP_TON[lg], (cl.get("grToWH"), cl.get("closingQty")))
        check("B3 %s moi khoa co nhan cua data == columns.nhan(khoa, %s)" % (lg, lg),
              cl == mong(pr.get("data") or [], lg), (cl, mong(pr.get("data") or [], lg)))
        if lg == "vi":
            RESP_VI = copy.deepcopy(b)

    # B4: moi view x moi ngon ngu
    for ten, rows in sorted(VIEWS.items()):
        _ROWS["v"] = rows
        for lg in LG:
            code, b = hoi(client, CAU[lg], "b109-%s-%s" % (ten, lg), lg)
            pr = b.get("planner_result") or {}
            data = pr.get("data") or []
            cl = pr.get("column_labels")
            m = mong(data, lg)
            check("B4 %s %s column_labels == nhan(khoa, lg) cho moi khoa co nhan" % (ten, lg),
                  code == 200 and cl == m, (code, cl, m))
            tho = [k for r in data if isinstance(r, dict) for k in r if k in columns.NHAN and k not in (cl or {})]
            check("B5 %s %s khong khoa NHAN nao thieu nhan" % (ten, lg), not tho, tho[:5])
            bang = next((x for x in (b.get("blocks") or []) if isinstance(x, dict) and x.get("type") == "table"
                         and not str(x.get("id") or "").startswith("tv")), None)
            if bang is not None:
                lech = [(c["key"], c["label"], (cl or {}).get(c["key"])) for c in bang.get("columns") or []
                        if c["key"] in (cl or {}) and c["label"] != cl[c["key"]]]
                check("B6 %s %s nhan khoi table == column_labels (mot nguon)" % (ten, lg), not lech, lech[:5])
    _ROWS["v"] = VIEWS["phai_sinh"]
    code, b = hoi(client, CAU["ko"], "b109-ps", "ko")
    cl = (b.get("planner_result") or {}).get("column_labels") or {}
    check("B7 ko khoa phai sinh mang nhan goc + hau to, cot la vang mat",
          cl.get("plan_attainment_percent__gop") == "달성률 % (Σ분자÷Σ분모)" and cl.get("oee_pct__min") == "OEE % (최소)"
          and "cot_la_b109" not in cl, cl)

    # B8: bang rong -> column_labels {} (FE roi ve; khong loi)
    _ROWS["v"] = []
    for lg in LG:
        code, b = hoi(client, CAU[lg], "b109-rong-" + lg, lg)
        pr = b.get("planner_result")
        check("B8 %s bang rong -> 200, column_labels rong" % lg,
              code == 200 and (not isinstance(pr, dict) or pr.get("column_labels") in ({}, None)), (code, pr))

    # B9: reverse case — a frameless ticket still asks the period back and
    # carries no column_labels (the old B1 behaviour, now pinned).
    _ROWS["v"] = VIEWS.get("supply.inout_dw") or []
    code, b = hoi(client, CAU["vi"], "b109-khong-ky-vi", "vi", khung=False)
    pr = b.get("planner_result") or {}
    check("B9 vi frameless ticket -> clarify period, no column_labels",
          code == 200 and (b.get("intent") or {}).get("intent") == "clarify"
          and (b.get("intent") or {}).get("source") == "period"
          and pr.get("column_labels") is None and not (pr.get("data") or []),
          (code, b.get("intent"), pr.get("column_labels")))
finally:
    appmod.planner = _goc_planner
    restore()
    logging.disable(logging.NOTSET)

# ============================================================================ D. eval A11b/c/d (bo cham run_eval)
sys.path.insert(0, os.path.join(HERE, "eval"))
import yaml  # noqa: E402

import run_eval  # noqa: E402

_ds = yaml.safe_load(open(os.path.join(HERE, "eval", "cases_a.yaml"), encoding="utf-8"))
_ds = _ds.get("cases", []) if isinstance(_ds, dict) else _ds
for cid in ("A11b", "A11c", "A11d"):
    c = next((x for x in _ds if isinstance(x, dict) and x.get("id") == cid), None)
    check("D0 %s co trong cases_a.yaml" % cid, c is not None)
    if not c:
        continue
    exp_ = c.get("expect") or {}
    check("D1 %s kiem khoa ky thuat + tieu de hien thi" % cid,
          exp_.get("required_columns") == ["grToWH", "giToLine", "closingQty"]
          and exp_.get("required_labels") == ["Nhập kho", "Xuất cho line", "Tồn cuối kỳ"], exp_)
    hinh = {"expect": {k: exp_[k] for k in ("required_columns", "required_labels") if k in exp_}}
    errs = run_eval.score_resp(hinh, RESP_VI) if "RESP_VI" in globals() else ["khong co phan hoi vi"]
    check("D2 %s phan hoi /analyze vi (B1) dat required_columns + required_labels" % cid, not errs, errs)
    hong = copy.deepcopy(RESP_VI) if "RESP_VI" in globals() else {}
    (hong.get("planner_result") or {}).pop("column_labels", None)
    check("D3 %s bo column_labels -> required_labels SAI (bo cham khong dat oan)" % cid,
          bool(run_eval.score_resp(hinh, hong)))

# ============================================================================ C. FE
node = shutil.which("node")
check("C0 co node trong PATH", bool(node))
if node:
    bang_that = {lg: {k: columns.nhan(k, lg) for k in TAT_CA + PHAI_SINH} for lg in LG}
    r = subprocess.run([node, "--test", os.path.join("src", "utils", "columnTitle.test.mjs")], cwd=FE,
                       capture_output=True, timeout=120,
                       env=dict(os.environ, B109_NHAN=json.dumps(bang_that, ensure_ascii=False)))
    out = r.stdout.decode("utf-8", "replace")
    so = {k: int(v) for k, v in re.findall(r"^# (tests|pass|fail) (\d+)$", out, re.M)}
    check("C1 node --test columnTitle 0 ca hong, du 6 ca", r.returncode == 0 and so.get("fail") == 0
          and so.get("pass", 0) >= 6, (r.returncode, so, out[-1500:]))


def doc(p):
    return open(os.path.join(FE, "src", p), encoding="utf-8").read()


mb, app_src, i18n_src = doc("components/MessageBubble.jsx"), doc("App.jsx"), doc("utils/columnI18n.js")
# cach lach 3: FE dat tieu de khong qua nhan backend
hai_doi = re.findall(r"getColumnTitle\(\s*[^,()]+,\s*[^,()]+\)", mb)
check("C2 MessageBubble: moi getColumnTitle(...) truyen nhan backend (3 doi so)", not hai_doi, hai_doi)
check("C3 getColumnTitle uy quyen cho chooseColumnTitle (nhan backend truoc bang FE)",
      re.search(r"export function getColumnTitle\([^)]*labels[^)]*\)\s*\{\s*return chooseColumnTitle\(key, labels,", i18n_src)
      is not None)
check("C4 TableMessage nhan columnLabels; ExportButton CSV dung titleOf",
      "columnLabels }) {" in mb and "titleOf={titleOf}" in mb and "<th key={c}>{titleOf(c)}</th>" in mb)
check("C5 MessageBubble truyen message.columnLabels cho bang va bieu do",
      mb.count("columnLabels={message?.columnLabels || null}") == 2)
check("C6 tin tu response mang planner_result.column_labels",
      "payload?.planner_result?.column_labels" in app_src
      and 'type: "table", locale: currentLocale, rows, decision, columnLabels }' in app_src
      and 'type: "chart", locale: currentLocale, rows, decision, chartSpec, columnLabels }' in app_src)
# moi tin bang dung lai bang cu (dataset / lastTable) mang nhan cua bang do
dong = app_src.split("\n")
thieu = [i + 1 for i, l in enumerate(dong) if re.search(r"decision: (dataset|lastTable)\.decision,", l)
         and "columnLabels:" not in dong[i + 1]]
check("C7 moi tin bang dung lai du lieu cu mang columnLabels (%d cho)" % sum(
    1 for l in dong if re.search(r"decision: (dataset|lastTable)\.decision,", l)), not thieu, thieu)
check("C8 an / hien cot so theo nhan cot backend (keysForLabel)",
      "keysForLabel(s, columnLabels)" in app_src and "mapColumnPhraseToKeys(tok, columnLabels)" in app_src)

print("\n%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
