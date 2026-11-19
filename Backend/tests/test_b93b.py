# -*- coding: utf-8 -*-
"""B93b — MES tra 404/5xx/599 o san luong / OEE / dung may / loi chat luong (mes_api_adapter + oee_service) di CHUNG
duong B93: /analyze tra HTTP 200 + error mes_http_error + cau "MES chua tra duoc du lieu (loi N)" theo vi/en/ko, khong
traceback, khong lo token / URL, so trong cau chi la ma HTTP. ConnectTimeout/ReadTimeout van mes_unreachable;
401/403/601 va MES 200 y het ban 553c4d3. Ban 553c4d3 tai hien loi (404 san luong -> 500, 5xx -> mes_unreachable).
Them: nhanh GET / POST truc tiep cua ApiDataAdapter (httpx.MockTransport) va 3 dot bien trong mkdtemp.

0 Groq, 0 MES, 0 DB. Chay: python tests/test_b93b.py (tu Backend). Ban so sanh doi bang bien B93B_GOC.
"""
import contextlib
import asyncio
import copy
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
PROBE = os.path.join(HERE, "_b93b_hanh_vi.py")
GOC = os.environ.get("B93B_GOC", "553c4d3")
SVC = "TOK-OK-b93-dich-vu-hop-le"
TOK = "TOK-GIA-b93-nguoi-hoi-bi-mat"

fails = total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def chay_probe(backend, chon=None):
    args = [sys.executable, PROBE, backend] + ([",".join(chon)] if chon else [])
    r = subprocess.run(args, cwd=BACKEND, capture_output=True, text=True, timeout=900)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        print("GHI CHU probe %s loi: %s" % (backend, (r.stderr or "")[-2000:]))
        return {"kq": {}, "log": ""}


sys.path.insert(0, HERE)
from _khung_chung import bo_khoi_text_b106, loi_khoi_text_b106, bo_khung, co_khung, bo_nhan_v5, loi_nhan_v5  # noqa: E402  B98+B101 (gop S1 22/10): dong khung moi, dung chung
from _khung_chung import cu_sang_moi_c34  # noqa: E402  gop-2610-fix: MUSE-C34 tong thieu -> None
from _khung_chung import old_to_new_g3_total  # noqa: E402  G3-FIX N2: planner total sums source fields

# MES 200 fixture of _b93_mes_loi_http_hanh_vi._body_ok: qty = 10 * (i + 1) for 3 rows; G3-FIX N2 total = their sum,
# computed here from the fixture (not copied from the answer).
FIXTURE_TOTAL = float(sum(10 * (i + 1) for i in range(3)))
FIXTURE_ROWS = 3  # rows built by _b93_mes_loi_http_hanh_vi._body_ok (range(3))
from _n9_b93c_lock_map import old_to_new_b93c_b93b  # noqa: E402  MUSE-N9-B93C single-month lock map
from _khung_chung import strip_answer_locale  # noqa: E402  B112: top-level locale, checked per case
from _khung_chung import drop_new_info_lines  # noqa: E402  B10 phan B V2 (DEM5-V2): dong ℹ️ moi (quet ngoai ky, lenh thieu KH, dung khong HL)
from _khung_chung import sign_in_sentence, swap_sentence  # noqa: E402  HF-B1: intentional sign-in sentence


def _kiem_cu_sang_moi_c34():
    """Bo dich C34 chi duoc dich DUNG 0 -> None o tong + kieu cot rong; moi khac khac phai con lech."""
    def _b(v, typ, al, extra=None):
        r = {"month": None, "totalPlanQty": v, "factoryCode": "TMS"}
        r.update(extra or {})
        return {"planner_result": {"data": [dict(r)]},
                "blocks": [{"type": "table", "columns": [{"key": "month", "type": "text", "align": "left"},
                                                         {"key": "totalPlanQty", "type": typ, "align": al}],
                            "rows": [dict(r)]}]}
    moi = _b(None, "text", "left")
    check("C34 dich: cu 0.0/number -> y het moi None/text", cu_sang_moi_c34(_b(0.0, "number", "right"), moi) == moi)
    check("C34 dich: cu 0 (int) -> y het moi", cu_sang_moi_c34(_b(0, "number", "right"), moi) == moi)
    check("C34 khong dich: cu 5.0 (so that) -> van lech", cu_sang_moi_c34(_b(5.0, "number", "right"), moi) != moi)
    check("C34 khong dich: cu False -> van lech", cu_sang_moi_c34(_b(False, "boolean", "left"), moi) != moi)
    check("C34 khong dich: khoa khac doi (month) -> van lech",
          cu_sang_moi_c34(_b(0.0, "number", "right", {"month": "2026-09"}), moi) != moi)
    check("C34 khong dich: cot moi doi sang kieu khac text/left (date) -> van lech",
          cu_sang_moi_c34(_b(0.0, "number", "right"), _b(None, "date", "left")) != _b(None, "date", "left"))
    m3 = {"planner_result": {"data": [{"lineCode": "L1", "orderCount": None}]}}
    check("C34 khong dich: khoa ngoai C34_TONG (orderCount 0 -> None) -> van lech",
          cu_sang_moi_c34({"planner_result": {"data": [{"lineCode": "L1", "orderCount": 0}]}}, m3) != m3)


_kiem_cu_sang_moi_c34()

# B105 (deliberate): the defect vehicle question is now "by line". On it the pinned commit read the factory
# name as a line filter (filters.lineName == "TMS", "tên line TMS" in the filter sentence); current code
# drops that wrong filter. Map exactly that out of the pin for the defect cases; everything else stays exact.
_B105_WRONG_LINE = " · tên line TMS"


def old_to_new_b105(name, old):
    if not name.startswith("loi_"):
        return old
    if isinstance(old, str):
        return old.replace(_B105_WRONG_LINE, "")
    if isinstance(old, dict):
        return {k: old_to_new_b105(name, v) for k, v in old.items()
                if not (k == "lineName" and v == "TMS" and "from" in old and "to" in old)}
    if isinstance(old, list):
        return [old_to_new_b105(name, v) for v in old]
    return old


def _check_old_to_new_b105():
    pin = {"filters": {"from": "a", "to": "b", "lineName": "TMS"}, "t": "x · tên line TMS · y"}
    assert old_to_new_b105("loi_vi_ok_user", pin) == {"filters": {"from": "a", "to": "b"}, "t": "x · y"}
    assert old_to_new_b105("sl_vi_ok_user", pin) == pin
    other = {"filters": {"from": "a", "to": "b", "lineName": "CA01"}}
    assert old_to_new_b105("loi_vi_ok_user", other) == other


_check_old_to_new_b105()


def chuan(raw):
    """Bo truong doi theo lan chay (session_id, request_id) va dong khung B98 truoc khi so voi ban cu."""
    try:
        d = json.loads(raw)
    except Exception:  # noqa: BLE001
        return raw
    # HOA-e470fff: bo DUNG khoi text + text_ref do B106 them (xem _khung_chung.bo_khoi_text_b106); co kiem rieng ben duoi
    d, _ = bo_khoi_text_b106(d)
    d, _ = strip_answer_locale(d)
    # GS E554: the old intent parser was removed (2de17908); the new body has no
    # 'intent' block at all (.intent.intent / .intent.raw_query / .intent.source)
    # and the frontend never read it -> drop the whole 'intent' key on both sides.
    # No other key is dropped here.
    if isinstance(d, dict):
        d.pop("intent", None)
    # B10 phan B V2 (DEM5-V2): decision.filters._scope + decision.group_by chi co o ban moi (xem test_b93_tester);
    # bo o ca hai ben; phan con lai van so y het.
    if isinstance(d, dict) and isinstance(d.get("decision"), dict):
        _flt = d["decision"].get("filters")
        if isinstance(_flt, dict) and "_scope" in _flt:
            d["decision"]["filters"] = {k: v for k, v in _flt.items() if k != "_scope"}
        if "group_by" in d["decision"]:
            d["decision"] = {k: v for k, v in d["decision"].items() if k != "group_by"}

    def _bo(x):
        if isinstance(x, str):
            return drop_new_info_lines(bo_khung(x))  # B10 phan B V2 (DEM5-V2): dong ℹ️ moi sau ban chup
        if isinstance(x, dict):
            return {k: _bo(v) for k, v in x.items() if k not in ("session_id", "request_id")}
        if isinstance(x, list):
            return [_bo(v) for v in x]
        return x
    # BAI 56 v5 (co chu y): nhan cot / link theo ngon ngu -> bo nhan roi so; nhan kiem rieng (loi_nhan_v5)
    return bo_nhan_v5(_bo(d))


def _kiem_map_e172():
    """E554/E172 (B): the whole 'intent' block is dropped on both sides (the new body has none);
    the N9 map must not re-add decision.group_by after chuan() dropped it."""
    cu = {"intent": {"intent": "statistic", "entity": "loss_time", "source": "b93"},
          "decision": {"group_by": ["month", "equipment"], "template_id": "loss.machine.month", "metrics": None},
          "blocks": []}
    moi = {"decision": {"template_id": "loss.machine", "metrics": None}, "blocks": []}
    check("E554/E172 map: whole intent block + group_by (dung_vi) cu == moi",
          old_to_new_b93c_b93b(chuan(json.dumps(cu)), "dung_vi_ok_user") == chuan(json.dumps(moi)))
    check("E172 map: group_by khong bi them lai khi ca hai ben da bo",
          "group_by" not in (old_to_new_b93c_b93b(chuan(json.dumps(moi)), "loi_vi_ok_user") or {}).get("decision", {}))


_kiem_map_e172()


def _template_line(tool_name, chi_so0):
    """E172 (C): the tool's line template, read from config: default dimension of the ticket path is [line] when the
    tool allows it (H64); among templates.yaml entries with that entity + group_by, the one providing the ticket metric."""
    import yaml
    cfg = os.path.join(BACKEND, "app", "config")
    tools = yaml.safe_load(open(os.path.join(cfg, "tools.yaml"), encoding="utf-8"))["tools"]
    tool = next(t for t in tools if t.get("name") == tool_name)
    dims = ["line"] if "line" in (tool.get("group_by") or []) else []
    tpls = yaml.safe_load(open(os.path.join(cfg, "templates.yaml"), encoding="utf-8"))["templates"]
    cand = [t for t in tpls if t.get("entity") == tool.get("entity")
            and ([t["group_by"]] if isinstance(t.get("group_by"), str) else list(t.get("group_by") or [])) == dims
            and chi_so0 in (t.get("provides") or []) and not t.get("order_by")]
    # first in file order: the plain default view of the entity at that dimension (sorted/pareto views carry order_by)
    return cand[0] if cand else {}


def _kiem_tuong_minh_sl_oee(ten, loai, raw):
    """E172 (C): explicit checks replacing the 553c4d3 body equality for sl_*/oee_* ok cases.
    Old -> new: sl prod.po.actual.month -> prod.achievement.line; oee oee.default -> oee.line (metrics ['oee'] -> None).
    Reason: ticket path (prod), H64 default line dimension, E172. Numbers come from the probe MES fixture."""
    try:
        d = json.loads(raw)
    except Exception:  # noqa: BLE001
        d = {}
    dec = d.get("decision") or {}
    tool = "san_luong" if loai == "sl" else "oee"
    cs0 = "actual_production_qty" if loai == "sl" else "oee"
    tpl = _template_line(tool, cs0)
    check("%s: E172 template line doc duoc tu templates.yaml (%s)" % (ten, tpl.get("id")), bool(tpl))
    check("%s: E172 decision.template_id = template line" % ten, dec.get("template_id") == tpl.get("id"))
    pr = d.get("planner_result") or {}
    rows = pr.get("data") or []
    if loai == "sl":
        check("%s: E172 decision.metrics = chi_so phieu" % ten, dec.get("metrics") == [cs0])
        check("%s: E172 tong thuc = FIXTURE_TOTAL" % ten,
              sum(r.get("totalActualQty") or 0 for r in rows) == FIXTURE_TOTAL)
        check("%s: E172 orderCount = so dong fixture" % ten,
              sum(r.get("orderCount") or 0 for r in rows) == FIXTURE_ROWS)
        bang = [b for b in (d.get("blocks") or []) if b.get("type") == "table"]
        check("%s: E172 bang co 1 khoi table, so nhu planner" % ten, len(bang) == 1 and
              sum(r.get("totalActualQty") or 0 for r in (bang[0].get("rows") or [])) == FIXTURE_TOTAL and
              sum(r.get("orderCount") or 0 for r in (bang[0].get("rows") or [])) == FIXTURE_ROWS)
        check("%s: E172 decision.provides = provides cua template" % ten, dec.get("provides") == tpl.get("provides"))
        # line view emits data notes with nothing truncated -> data_warnings [] (app.py data_notes); only [] allowed
        check("%s: E172 data_warnings vang hoac rong" % ten, d.get("data_warnings", []) == [])
    else:
        check("%s: E172 decision.metrics = None (sau A)" % ten, dec.get("metrics") is None)
        check("%s: E172 decision.provides = provides cua template" % ten, dec.get("provides") == tpl.get("provides"))
        check("%s: E172 fixture khong co ban ghi OEE -> data rong" % ten, rows == [] and pr.get("count") == 0)


def _bo_phan_tuong_minh(d):
    """E172 (C): drop the parts checked explicitly in _kiem_tuong_minh_sl_oee; the rest is compared with 553c4d3."""
    out = copy.deepcopy(d)
    if out.get("data_warnings") == []:
        out.pop("data_warnings")
    if isinstance(out.get("decision"), dict):
        # template_id/metrics/provides checked explicitly; measure/query_params/dimension_fields/params are copied from
        # the template entry, so they change with template_id (old month template vs new line template)
        out["decision"] = {k: v for k, v in out["decision"].items()
                           if k not in ("template_id", "metrics", "provides", "measure", "query_params",
                                        "dimension_fields", "params")}
    out["blocks"] = [b for b in (out.get("blocks") or []) if not (isinstance(b, dict) and b.get("type") == "table")]
    if isinstance(out.get("planner_result"), dict):
        out["planner_result"] = {k: v for k, v in out["planner_result"].items()
                                  if k not in ("data", "column_labels", "derived_column_labels")}
    return out


def ban_goc(dich):
    g = subprocess.run(["git", "-C", os.path.dirname(BACKEND), "archive", GOC, "Backend"], capture_output=True,
                       timeout=120)
    if g.returncode != 0 or not g.stdout:
        return None
    with tarfile.open(fileobj=io.BytesIO(g.stdout)) as tf:
        tf.extractall(dich, filter="data")
    return os.path.join(dich, "Backend")


# ---------------------------------------------------------------- 1. hanh vi tren cay hien tai
out = chay_probe(BACKEND)
kq, log = out.get("kq") or {}, out.get("log") or ""
sys.path.insert(0, HERE)
import _b93b_hanh_vi as P  # noqa: E402  (chi doc danh sach ca)

CA = P.tat_ca_ca()
check("probe tra du %d ca (duoc %d)" % (len(CA), len(kq)), len(kq) == len(CA))

DAU = {"vi": "MES chưa trả được dữ liệu", "en": "The MES did not return", "ko": "잠시 후 다시 시도해 주세요"}
KHAC = {"vi": ("The MES", "잠시"), "en": ("MES chưa", "잠시"), "ko": ("MES chưa", "The MES")}

# B111 (luat B1): ca "_svc" (khong gui token nguoi hoi) truoc day chay che do dich vu toi MES; nay khong token = can
# dang nhap MES: 0 luot MES, error mes_login_required, cau "dang nhap MES" dung locale.
DANG_NHAP = {"vi": "đăng nhập MES", "en": "sign in to the MES", "ko": "MES에 로그인"}
for ten, loai, loc, kieu, gt, tok in CA:
    v = kq.get(ten) or {}
    raw, txt = v.get("raw") or "", v.get("chat_text") or ""
    check("%s: HTTP 200 (duoc %s)" % (ten, v.get("http")), v.get("http") == 200)
    check("%s: khong Traceback" % ten, "traceback" not in raw.lower())
    check("%s: khong lo token" % ten, TOK not in raw and SVC not in raw)
    if not tok:
        check("%s: khong token -> 0 luot MES (%s)" % (ten, v.get("goi")), not v.get("goi"))
        check("%s: khong token -> mes_login_required (duoc %s)" % (ten, v.get("error")),
              v.get("error") == "mes_login_required")
        check("%s: cau dang nhap MES dung locale %s" % (ten, loc), DANG_NHAP[loc] in txt)
        continue
    check("%s: co goi MES" % ten, bool(v.get("goi")))
    if kieu == "http":
        check("%s: error mes_http_error (duoc %s)" % (ten, v.get("error")), v.get("error") == "mes_http_error")
        check("%s: cau dung locale %s" % (ten, loc), DAU[loc] in txt and not any(k in txt for k in KHAC[loc]))
        check("%s: so trong cau chi la ma %d" % (ten, gt), set(re.findall(r"\d+", txt)) == {str(gt)})
        check("%s: khong lo URL" % ten, "invalid" not in txt and "/api/rest" not in txt and "http" not in txt)
        luu = v.get("luu") or []
        check("%s: luu tin assistant = chat_text" % ten, len(luu) == 1 and luu[0].get("content") == txt)
    elif kieu == "loi":
        check("%s: loi mang that -> mes_unreachable (duoc %s)" % (ten, v.get("error")),
              v.get("error") == "mes_unreachable")
        check("%s: luu tin assistant" % ten, len(v.get("luu") or []) == 1)

for code in (404, 500, 502, 503, 504, 599):
    check("log co 'MES tra loi HTTP %d tai'" % code, "MES tra loi HTTP %d tai " % code in log)
check("log khong lo token", TOK not in log and SVC not in log)
# Traceback trong log chi duoc la loi mang that (logger.exception cu cua nhanh timeout), khong phai loi HTTP
_tb = [re.search(r"^(\w[\w.]*):", k, re.M) for k in log.split("Traceback (most recent call last):")[1:]]
check("log: moi Traceback la ConnectTimeout/ReadTimeout (duoc %s)" % sorted({m.group(1) if m else "?" for m in _tb}),
      all(m and m.group(1) in ("httpx.ConnectTimeout", "httpx.ReadTimeout") for m in _tb))
check("log khong co mes_upstream_non_200 / HTTPStatusError traceback",
      "mes_upstream_non_200" not in log and not any(m and "HTTPStatusError" in m.group(1) for m in _tb))

# ---------------------------------------------------------------- 1b. E172 (C): sl/oee ok — khang dinh tuong minh tren cay hien tai
for ten, loai, loc, kieu, gt, tok in CA:
    if loai in ("sl", "oee") and kieu == "ok" and tok:
        _kiem_tuong_minh_sl_oee(ten, loai, (kq.get(ten) or {}).get("raw") or "")

# ---------------------------------------------------------------- 2. ban goc: quyen / 200 y het; tai hien loi
chon_cu = [c[0] for c in CA if c[3] in ("quyen", "ok") and c[5]]  # B111: ca khong token da kiem o tren
chon_ok = {c[0] for c in CA if c[3] == "ok"}
TAI_HIEN = ["sl_vi_h404_user", "loi_vi_h404_user", "sl_vi_h502_user", "oee_vi_h500_user", "dung_en_h503_svc"]
tmp = tempfile.mkdtemp(prefix="b93b_goc_")
try:
    goc = ban_goc(tmp)
    check("tao duoc ban %s de so (git archive)" % GOC, goc is not None)
    if goc:
        kq_cu = chay_probe(goc, chon_cu + TAI_HIEN).get("kq") or {}
        check("ban %s tra du %d ca (duoc %d)" % (GOC, len(chon_cu) + len(TAI_HIEN), len(kq_cu)),
              len(kq_cu) == len(chon_cu) + len(TAI_HIEN))
        for ten in chon_cu:
            moi, cu = kq.get(ten) or {}, kq_cu.get(ten) or {}
            # HF-B1 (owner 31/10, intentional): MES 401 to the user token -> fixed sign-in sentence; swap it back to
            # GOC's sentence so everything else must still be identical
            _c = next(c for c in CA if c[0] == ten)
            if _c[3] == "quyen" and _c[4][0] == 401 and "_ko_" not in ten:
                _new = sign_in_sentence(_c[2])
                check("%s: sign-in sentence (HF-B1)" % ten, bo_khung(moi.get("chat_text")) == _new)
                moi = swap_sentence(moi, _new, cu.get("chat_text"))
            check("%s: http nhu %s" % (ten, GOC), moi.get("http") == cu.get("http") and cu.get("http") is not None)
            _case_loc = next(c[2] for c in CA if c[0] == ten)
            _got_loc = strip_answer_locale(json.loads(moi.get("raw") or "{}"))[1]
            check("%s: B112 locale = %s (got %r)" % (ten, _case_loc, _got_loc), _got_loc == _case_loc)
            # B98+B101 (co chu y): MES 200 co du lieu -> mo dau bang dong khung; bo khung roi so y het ban goc
            if ten in chon_ok:
                check("%s: co dong khung (B98)" % ten, co_khung(moi.get("chat_text")))
                _loc = next(c[2] for c in CA if c[0] == ten)
                _ln = loi_nhan_v5(moi.get("raw") or "", _loc)
                check("%s: nhan cot / link theo %s (BAI 56 v5) %s" % (ten, _loc, _ln[:3]), not _ln)
            # BAI56 (yeu cau: "day du vi/en/ko"): ban goc tra cau ko bang TIENG ANH (khuyet ban dich). Nay nhanh quyen/loi
            # o ko phai ra tieng Han; vi/en van y het ban goc. Ca ko chi con kiem: co Hangul, khong lo token, hinh dang body.
            if "_ko_" in ten and (bo_khung(moi.get("chat_text")) != cu.get("chat_text")):
                check("%s: ko -> cau tieng Han (BAI56, ban goc tra tieng Anh)" % ten,
                      bool(re.search("[\uac00-\ud7a3]", moi.get("chat_text") or "")))
                # BAI59-dong (S2 26/10): cau ko toi dung nhanh nhu vi (19dd53d0); phan doi: loi_ko_ok_user cung khoa body voi
                # CAU VI TUONG DUONG (loi_vi_ok_user: defect, 0 dong, khong co "insights"), khong con khoa cua nhanh Production sai
                _ref = (kq.get("loi_vi_ok_user") or {}) if ten == "loi_ko_ok_user" else cu
                _km = set(strip_answer_locale(json.loads(moi.get("raw") or "{}"))[0].keys())
                _kr = set(strip_answer_locale(json.loads(_ref.get("raw") or "{}"))[0].keys())
                # GS E554: the whole 'intent' key is dropped on both sides (see chuan()).
                _km.discard("intent")
                _kr.discard("intent")
                if ten.startswith(("sl_", "oee_")):
                    # E172 (C): data_warnings == [] already checked explicitly in _kiem_tuong_minh_sl_oee
                    _km.discard("data_warnings")
                check("%s: ko body khac ban goc chi o cau (cung khoa)" % ten, sorted(_km) == sorted(_kr))
            else:
                check("%s: chat_text (bo khung) nhu %s" % (ten, GOC),
                      drop_new_info_lines(bo_khung(moi.get("chat_text"))) ==
                      drop_new_info_lines(old_to_new_b105(ten, cu.get("chat_text"))))
                # gop-2610-fix: MUSE-C34 (co chu y, luat chu SP 24/10): tong planner thieu so 0.0 -> None; dich DUNG phan
                # do o ban goc (cu_sang_moi_c34), con lai y het
                _m = chuan(moi.get("raw") or "")
                _cu2 = old_to_new_b93c_b93b(old_to_new_b105(ten, old_to_new_g3_total(
                    cu_sang_moi_c34(chuan(cu.get("raw") or ""), _m), _m, FIXTURE_TOTAL)), ten)
                if ten.startswith(("sl_", "oee_")):
                    # E172 (C): template/so da kiem tuong minh o 1b; o day chi so phan con lai + khoa cap 1 voi 553c4d3.
                    check("%s: E172 khoa cap 1 nhu %s" % (ten, GOC),
                          sorted(_bo_phan_tuong_minh(_m).keys()) == sorted(_bo_phan_tuong_minh(_cu2).keys()))
                    check("%s: E172 body con lai (bo phan tuong minh) nhu %s" % (ten, GOC),
                          _bo_phan_tuong_minh(_m) == _bo_phan_tuong_minh(_cu2))
                else:
                    check("%s: body (bo session_id/request_id/khung) nhu %s" % (ten, GOC), _m == _cu2)
            # HOA-e470fff: phan B106 them (khoi text + text_ref) phai CO va dung: notice giu nguyen ma / cau, khoi text dung truoc
            if ten not in chon_ok:
                check("%s: khoi text B106 ton tai, text_ref dung, cau = message" % ten,
                      not loi_khoi_text_b106(moi.get("raw") or ""))
            if "_ko_" in ten and ten not in chon_ok and (bo_khung(moi.get("chat_text")) != cu.get("chat_text")):
                check("%s: ko tin luu = chat_text (BAI56)" % ten,
                      len(moi.get("luu") or []) == len(cu.get("luu") or []) and all(re.search("[\uac00-\ud7a3]", x.get("content") or "") for x in (moi.get("luu") or [])))
            else:
                check("%s: tin luu (bo khung) nhu %s" % (ten, GOC),
                      [dict(x, content=drop_new_info_lines(bo_khung(x.get("content"))))
                       if isinstance(x, dict) else x for x in (moi.get("luu") or [])] ==
                      # BAI59-dong (S2 26/10): cau ko toi dung nhanh nhu vi (19dd53d0); phan doi: tin luu cua loi_ko_ok_user == tin luu cua
                      # loi_vi_ok_user (defect 0 dong), khong con "Retrieved 1 records" cua nhanh Production sai
                      ((kq.get("loi_vi_ok_user") or {}).get("luu") if ten == "loi_ko_ok_user" else cu.get("luu")))
        # tai hien: ban goc 404 san luong / loi -> 500; 5xx -> cau "khong ket noi duoc" (mes_unreachable)
        for ten in TAI_HIEN[:2]:
            check("ban %s: %s -> HTTP 500 (tai hien)" % (GOC, ten), (kq_cu.get(ten) or {}).get("http") == 500)
        for ten in TAI_HIEN[2:]:
            check("ban %s: %s -> mes_unreachable (tai hien)" % (GOC, ten),
                  (kq_cu.get(ten) or {}).get("error") == "mes_unreachable")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

for ten in chon_cu:
    v = kq.get(ten) or {}
    if "_ok_" in ten:
        check("%s: MES 200 khong co error" % ten, v.get("error") is None)
    else:
        check("%s: quyen di nhanh cu (khong mes_http_error)" % ten,
              v.get("error") in ("no_permission", "mes_unauthorized"))

# ---------------------------------------------------------------- 3. nhanh GET / POST truc tiep cua ApiDataAdapter
os.environ.update({"REDIS_ENABLED": "false", "EXTERNAL_API_BASE_URL": "http://mes-gia.invalid",
                   "EXTERNAL_API_TOKEN": SVC})
os.environ.pop("EXTERNAL_API_PREFIX", None)
sys.path.insert(0, BACKEND)
import httpx  # noqa: E402
from app.adapters import mes_api_adapter  # noqa: E402
from app.adapters.mes_api_adapter import ApiDataAdapter  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402

MA = [None]


# BAI 54 v3 — ly do khai o file nay: _goi()/ca loi HTTP goi thang ApiDataAdapter()._execute_api (token trong plan), khong qua /analyze; ca /analyze KHONG khai (di cua vao that)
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


def _goi(ke):
    # BAI 55: production_order_search qua mes_gateway (GET co cache) -> bo cache trong tien trinh moi lan doi ma
    mes_gateway._mem_cache.clear()
    return _chay_dich_vu(ApiDataAdapter()._execute_api(dict(ke)))
_goc_client = httpx.AsyncClient


def _client_gia(*a, **kw):
    kw.pop("transport", None)
    ma = MA[0]
    body = json.dumps({"data": []}) if ma == 200 else json.dumps({"statusCode": "loi_gia_%d" % ma})
    return _goc_client(*a, transport=httpx.MockTransport(lambda req: httpx.Response(ma, text=body)), **kw)


KE = {"get": {"action": "production_order_search", "filters": {"from": "2026-09-01", "to": "2026-09-30",
                                                                "factoryCode": "TMS"},
              "auth": {"mes_token": TOK}},
      # BAI 55: nhanh POST /report (plan khong endpoint) da bo -> nhanh POST con lai la template POST
      "post": {"action": "bao_cao_b93b", "endpoint": "/bao-cao/b93b", "method": "POST", "factoryCode": "TMS",
               "auth": {"mes_token": TOK}}}
httpx.AsyncClient = _client_gia
try:
    MA[0] = 404
    try:
        _chay_dich_vu(ApiDataAdapter()._execute_api({"action": "bao_cao_b93b", "factoryCode": "TMS",
                                                   "auth": {"mes_token": TOK}}))
        check("khong endpoint: nem MesChuaCoApi (BAI 55, khong goi /report)", False)
    except Exception as e:  # noqa: BLE001
        check("khong endpoint: nem MesChuaCoApi (BAI 55, khong goi /report) (duoc %s)" % type(e).__name__,
              type(e).__name__ == "MesChuaCoApi")
    for nhanh, ke in KE.items():
        for ma in (404, 500, 502, 503, 599):
            MA[0] = ma
            try:
                _goi(ke)
                check("%s %d: nem HTTPStatusError" % (nhanh, ma), False)
            except httpx.HTTPStatusError as e:
                check("%s %d: response.status_code" % (nhanh, ma), e.response.status_code == ma)
                check("%s %d: request.method" % (nhanh, ma), e.request.method == nhanh.upper())
                check("%s %d: URL bo query, khong token" % (nhanh, ma),
                      "?" not in str(e.request.url) and TOK not in str(e.request.url) and TOK not in str(e))
            except Exception as e:  # noqa: BLE001
                check("%s %d: nem HTTPStatusError (duoc %s)" % (nhanh, ma, type(e).__name__), False)
        MA[0] = 200
        check("%s 200 rong -> [] (khong co du lieu nhu cu)" % nhanh,
              _goi(ke) == [])
        MA[0] = 401
        try:
            _goi(ke)
            check("%s 401: nem MesAuthError" % nhanh, False)
        except mes_api_adapter.MesAuthError:
            check("%s 401: nem MesAuthError" % nhanh, True)
        except Exception as e:  # noqa: BLE001
            check("%s 401: nem MesAuthError (duoc %s)" % (nhanh, type(e).__name__), False)
finally:
    httpx.AsyncClient = _goc_client

# ---------------------------------------------------------------- 4. dot bien (ban sao trong mkdtemp)
CHON_DB = ["%s_vi_%s_user" % (l, h) for l in P.LOAI for h in ("h404", "h502")]
DOT_BIEN = {
    "bo bat loi (app.py raise lai)": (
        [("app/app.py", "            return await _tra_loi_mes_http(e)", "            raise")],
        lambda v: v.get("http") == 200 and v.get("error") == "mes_http_error"),
    "nuot loi thanh rong": (
        [("app/adapters/mes_api_adapter.py",
          '    raise mes_gateway.loi_http(resp.status_code, url, method, "MES tra ma %d" % resp.status_code)',
          "    return None"),
         ("app/adapters/oee_service.py",
          '                raise mes_gateway.loi_http(resp.status_code, url, "GET", "MES %s tra ma %d" % '
          '(path, resp.status_code))', "                break")],
        lambda v: v.get("error") == "mes_http_error"),
    "OEE 5xx ve ConnectError": (
        [("app/adapters/oee_service.py",
          '                raise mes_gateway.loi_http(resp.status_code, url, "GET", "MES %s tra ma %d" % '
          '(path, resp.status_code))', '                raise mes_gateway.httpx.ConnectError("MES %s" % path)')],
        lambda v: v.get("error") == "mes_http_error"),
}
for ten_db, (sua, dung) in DOT_BIEN.items():
    d = tempfile.mkdtemp(prefix="b93b_db_")
    try:
        ban = os.path.join(d, "Backend")
        shutil.copytree(BACKEND, ban, ignore=shutil.ignore_patterns("tests", ".env*", "__pycache__", "*.pyc"))
        ok = True
        for f, a, b in sua:
            p = os.path.join(ban, f)
            s = open(p, encoding="utf-8").read()
            ok = ok and s.count(a) == 1
            open(p, "w", encoding="utf-8").write(s.replace(a, b))
        check("dot bien %r: chuoi goc co dung 1 lan" % ten_db, ok)
        kq_db = chay_probe(ban, CHON_DB).get("kq") or {}
        do = [t for t in CHON_DB if not dung(kq_db.get(t) or {})]
        check("dot bien %r bi bat (%d ca do)" % (ten_db, len(do)), len(kq_db) == len(CHON_DB) and bool(do))
    finally:
        shutil.rmtree(d, ignore_errors=True)

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
