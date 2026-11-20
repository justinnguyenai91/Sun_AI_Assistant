# -*- coding: utf-8 -*-
"""B93 — MES tra loi HTTP khong phai quyen (404/500/502/503/504/599) hay loi mang (ConnectTimeout/ReadTimeout) tren
duong nhap kho / xuat kho: /analyze tra HTTP 200 + cau than thien (co ma HTTP, theo vi/en/ko), khong traceback, khong
lo token, luu tin assistant. 401/403/601 giu y het ban 02cfdfa (chay cung bo gia tren ban 02cfdfa giai nen
vao thu muc tam); MES 200 (ok) theo chieu mac dinh duong phieu (E172: template mac dinh doc tu cau hinh +
so tinh tu fixture, phan con lai van so ban cu qua map). Them: mes_gateway.request that (httpx.MockTransport) gan ma + URL cho HTTPStatusError.

0 Groq, 0 MES, 0 DB. Chay: python tests/test_b93_mes_loi_http.py (tu Backend).
GHI CHU: ban so sanh mac dinh 02cfdfa (doi bang bien B93_GOC). Sau nay co y doi dau ra duong kho / nhanh quyen thi
cap nhat B93_GOC cho dung.
"""
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import io

def _dv_run(coro):
    """BAI 54 v5+: goi THANG mes_gateway (khong qua cua vao) phai khai quyen dich vu nhu cac bo khac."""
    from app.adapters import auth_plan as _ap
    with _ap.dich_vu("kiem_thu: test_b93: goi thang mes_gateway"):
        return asyncio.run(coro)


HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
PROBE = os.path.join(HERE, "_b93_mes_loi_http_hanh_vi.py")
GOC = os.environ.get("B93_GOC", "02cfdfa")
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
        return json.loads(r.stdout.strip().splitlines()[-1]), r
    except Exception:  # noqa: BLE001
        print("GHI CHU probe %s loi: %s" % (backend, (r.stderr or "")[-2000:]))
        return {"kq": {}, "log": ""}, r


sys.path.insert(0, HERE)
from _khung_chung import bo_khoi_text_b106, loi_khoi_text_b106, bo_khung, co_khung, bo_nhan_v5, loi_nhan_v5  # noqa: E402  B98+B101: dong khung moi, dung chung voi test_b93_tester
from _khung_chung import sign_in_sentence, swap_sentence  # noqa: E402  HF-B1: intentional sign-in sentence
from _khung_chung import strip_answer_locale  # noqa: E402  B112: top-level locale, checked per case
from _khung_chung import drop_new_info_lines  # noqa: E402  B10 phan B V2 (DEM5-V2): dong ℹ️ moi (quet ngoai ky, lenh thieu KH, dung khong HL)


def chuan(raw):
    """Bo truong doi theo lan chay (session_id, request_id) va dong khung B98 truoc khi so voi ban cu."""
    try:
        d = json.loads(raw)
    except Exception:  # noqa: BLE001
        return raw
    # GS E554: the old intent parser was removed (2de17908); the new body has no
    # 'intent' block at all (.intent.intent / .intent.raw_query / .intent.source)
    # and the frontend never read it, so drop the whole 'intent' key on BOTH
    # sides before comparing. No other key is dropped here.
    if isinstance(d, dict):
        d.pop("intent", None)
    # B112 (deliberate): top-level locale is new; its value is checked per case in section 1
    d, _ = strip_answer_locale(d)
    # HOA-e470fff: bo DUNG khoi text + text_ref do B106 them (xem _khung_chung.bo_khoi_text_b106); co kiem rieng ben duoi
    d, _ = bo_khoi_text_b106(d)

    # B10 phan B V2 (DEM5-V2): decision.filters._scope chi co o ban moi (xem test_b93_tester);
    # bo o ca hai ben; dong ℹ️ moi sau ban chup cung bo khoi moi chuoi (drop_new_info_lines).
    if isinstance(d, dict) and isinstance(d.get("decision"), dict):
        _flt = d["decision"].get("filters")
        if isinstance(_flt, dict) and "_scope" in _flt:
            d["decision"]["filters"] = {k: v for k, v in _flt.items() if k != "_scope"}
        # B10 phan B V2 (DEM5-V2): decision.group_by duoc ghi sau 02cfdfa; ban chup khong co -> bo o ca hai ben
        # (nhu test_b93_tester); so luong / block / ma loi van so y het.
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


# ---------------------------------------------------------------- E172: khang dinh tuong minh cho ca MES 200
# Cau tong khong chia_theo -> LLM that khong phat month (R3.3, E165); duong phieu lay chieu
# mac dinh cua cong cu. Body cu (02cfdfa, duong legacy) chia theo thang; body moi dung template
# mac dinh (group_by null) doc tu templates.yaml, so tinh tu fixture MES cua probe.
_FIXTURE_ROWS = 3  # _body_ok cua probe: 3 dong MES moi loai (qty 10/20/30, khong co truong planQty/actualQty)


def _template_mac_dinh(entity):
    """Template mac dinh (group_by null) cua cong cu, doc tu cau hinh (templates.yaml).
    Cung luat chon nhu QueryBuilder.find_template_with_metrics: khop entity+action thi uu tien
    template khong co group_by."""
    import yaml
    with open(os.path.join(BACKEND, "app", "config", "templates.yaml"), encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    for t in (doc.get("templates") or []):
        if isinstance(t, dict) and t.get("entity") == entity and t.get("action") == "statistic" and not t.get("group_by"):
            return t.get("id")
    return None


def _hang_ok(loai, loc):
    """Hang bang ky vong cho ca MES 200, tinh tu fixture: moi nhom gom _FIXTURE_ROWS dong MES;
    fixture khong co planQty/actualQty nen plan/actual = 0.0.
    E759: every receipt ticket now carries loai_nhap=mua (GS E555/E312-A1 gate, same fix as
    test_b93c_tester), so receipts keep only the PURCHASE group in every locale -- the ko
    question no longer yields 2 groups (PRODUCTION + PURCHASE) for lack of a scope; issue
    rows carry supplier type VENDOR, so partner_type is VENDOR (kept by the scope filter),
    not '?'.
    The new column docs_not_received (GS E264): the fixture has no actualQty/status,
    so every row is not received (actual 0.0, status '') -> docs_not_received = _FIXTURE_ROWS."""
    hang = {"month": "", "docs": _FIXTURE_ROWS, "docs_not_received": _FIXTURE_ROWS,
            "plan_qty": 0.0, "actual_qty": 0.0,
            "fulfillment_pct": None, "factoryCode": "TMS"}
    if loai == "nhap":
        return [dict(hang, type="PURCHASE")]
    return [dict(hang, partner_type="VENDOR")]


def _cot_ok(loai):
    """Cot bang ky vong o chieu mac dinh: chieu nhom dau tien + month/docs/cac chi so.
    The new column docs_not_received is always present, right after 'docs'."""
    dau = "type" if loai == "nhap" else "partner_type"
    return [dau, "month", "docs", "docs_not_received", "plan_qty", "actual_qty", "fulfillment_pct", "factoryCode"]


def _sap_hang(rows):
    return sorted(rows, key=lambda r: json.dumps(r, sort_keys=True, ensure_ascii=False))


def _bo_chieu(d):
    """Bo phan phu thuoc chieu khoi body da qua map, de so phan con lai voi ban cu:
    template_id, planner_result (data/count theo nhom), cot/hang bang, row_count khoi source."""
    if not isinstance(d, dict):
        return d
    d = dict(d)
    dec = d.get("decision")
    if isinstance(dec, dict):
        d["decision"] = {k: v for k, v in dec.items() if k != "template_id"}
    d.pop("planner_result", None)
    blocks = d.get("blocks")
    if isinstance(blocks, list):
        moi_blocks = []
        for bl in blocks:
            if not isinstance(bl, dict):
                moi_blocks.append(bl)
                continue
            bl = dict(bl)
            if bl.get("type") == "table":
                bl.pop("columns", None)
                bl.pop("rows", None)
                bl.pop("total_rows", None)
            if bl.get("type") == "source":
                bl.pop("row_count", None)
                # coverage.row_count = table rows (dimension dependent); checked explicitly against the table
                if isinstance(bl.get("coverage"), dict):
                    bl["coverage"] = {k: v for k, v in bl["coverage"].items() if k != "row_count"}
            moi_blocks.append(bl)
        d["blocks"] = moi_blocks
    return d


def _is_warehouse_decision(dec):
    """True when a decision (read from the NEW body) is a warehouse in/out one.

    Either the template id (wh.gr* / wh.gi*) or the fixed view (gr / gi) says so.
    """
    if not isinstance(dec, dict):
        return False
    template_id = str(dec.get("template_id") or "")
    if template_id.startswith("wh.gr") or template_id.startswith("wh.gi"):
        return True
    fixed = dec.get("fixed_params")
    return isinstance(fixed, dict) and str(fixed.get("view") or "") in ("gr", "gi")


def _bo_chieu_cap(moi_d, cu_d):
    """Strip the direction-dependent parts from a new/old body pair.

    As _bo_chieu, plus the E264 column: when the NEW decision provides
    unreceived_docs, the OLD one lacks it, and the NEW decision is a warehouse
    in/out decision, the key is inserted into the OLD provides at the NEW
    position, so the remaining bodies must still be identical. Any other
    decision difference still fails the comparison.
    """
    is_warehouse = _is_warehouse_decision(moi_d.get("decision") if isinstance(moi_d, dict) else None)
    moi = _bo_chieu(moi_d)
    cu = _bo_chieu(cu_d)
    if not isinstance(moi, dict) or not isinstance(cu, dict):
        return moi, cu
    moi_dec = moi.get("decision")
    cu_dec = cu.get("decision")
    if not isinstance(moi_dec, dict) or not isinstance(cu_dec, dict):
        return moi, cu
    moi_provides = moi_dec.get("provides")
    cu_provides = cu_dec.get("provides")
    if not isinstance(moi_provides, list) or "unreceived_docs" not in moi_provides:
        return moi, cu
    if not isinstance(cu_provides, list) or "unreceived_docs" in cu_provides:
        return moi, cu
    if not is_warehouse:
        return moi, cu
    cu_provides = list(cu_provides)
    cu_provides.insert(moi_provides.index("unreceived_docs"), "unreceived_docs")
    return moi, dict(cu, decision=dict(cu_dec, provides=cu_provides))


# ---------------------------------------------------------------- 1. hanh vi tren cay hien tai
out, _r = chay_probe(BACKEND)
kq, log = out.get("kq") or {}, out.get("log") or ""
sys.path.insert(0, HERE)
import _b93_mes_loi_http_hanh_vi as P  # noqa: E402  (chi doc danh sach ca; env cua probe khong anh huong test nay)

CA = P.tat_ca_ca()
check("probe tra du %d ca (duoc %d)" % (len(CA), len(kq)), len(kq) == len(CA))

# GS E319 (KO-CHONCAP-V2): ko labels come from ontology labels.endpoint (purchase_goods_receipt_search /
# goods_issue_search); the old ko values pinned the English fallback that round fixed.
NHAN = {("nhap", "vi"): "nhập kho mua hàng", ("nhap", "en"): "purchase goods receipt",
        ("nhap", "ko"): "구매 입고",
        ("xuat", "vi"): "xuất kho", ("xuat", "en"): "goods issue", ("xuat", "ko"): "출고"}
DAU = {"vi": "MES chưa trả được dữ liệu", "en": "The MES did not return", "ko": "잠시 후 다시 시도해 주세요"}
PATH = {"nhap": "/gr/", "xuat": "/gi/shipping/search"}

# B111 (luat B1): ca "_svc" (khong gui token nguoi hoi) truoc day chay che do dich vu toi MES; nay khong token = can
# dang nhap MES: 0 luot MES, error mes_login_required, cau "dang nhap MES" dung locale.
DANG_NHAP = {"vi": "đăng nhập MES", "en": "sign in to the MES", "ko": "MES에 로그인"}
for ten, loai, loc, kieu, gt, tok in CA:
    v = kq.get(ten) or {}
    raw, txt = v.get("raw") or "", v.get("chat_text") or ""
    check("%s: HTTP 200 (duoc %s)" % (ten, v.get("http")), v.get("http") == 200)
    check("%s: khong Traceback" % ten, "Traceback" not in raw and "traceback" not in raw.lower())
    check("%s: khong lo token" % ten, TOK not in raw and SVC not in raw)
    try:
        _top_loc = strip_answer_locale(json.loads(raw))[1]
    except Exception:  # noqa: BLE001
        _top_loc = None
    check("%s: top-level locale = %s (B112, got %s)" % (ten, loc, _top_loc), _top_loc == loc)
    if not tok:
        check("%s: khong token -> 0 luot MES (%s)" % (ten, v.get("goi")), not v.get("goi"))
        check("%s: khong token -> mes_login_required (duoc %s)" % (ten, v.get("error")),
              v.get("error") == "mes_login_required")
        check("%s: cau dang nhap MES dung locale %s" % (ten, loc), DANG_NHAP[loc] in txt)
        continue
    check("%s: co goi MES duong kho %s" % (ten, PATH[loai]), any(PATH[loai] in g for g in v.get("goi") or []))
    if kieu == "http":
        check("%s: error mes_http_error (duoc %s)" % (ten, v.get("error")), v.get("error") == "mes_http_error")
        check("%s: cau co ma %d" % (ten, gt), str(gt) in txt)
        check("%s: cau dung locale %s" % (ten, loc), DAU[loc] in txt)
        check("%s: cau co ten nghiep vu" % ten, NHAN[(loai, loc)] in txt)
        check("%s: khong lo URL/duong dan API" % ten, "invalid" not in txt and "/api/rest" not in txt)
        luu = v.get("luu") or []
        check("%s: luu tin assistant = chat_text" % ten, len(luu) == 1 and luu[0].get("content") == txt)
        check("%s: khong co so ngoai ma HTTP" % ten, set(re.findall(r"\d+", txt)) == {str(gt)})
    elif kieu == "loi":
        check("%s: timeout -> mes_unreachable (duoc %s)" % (ten, v.get("error")), v.get("error") == "mes_unreachable")
        check("%s: timeout luu tin assistant" % ten, len(v.get("luu") or []) == 1)

for code in (404, 500, 502, 503, 504, 599):
    check("log co 'MES tra loi HTTP %d tai /gr/purchase/search'" % code,
          "MES tra loi HTTP %d tai /gr/purchase/search" % code in log)
    check("log co 'MES tra loi HTTP %d tai /gi/shipping/search'" % code,
          "MES tra loi HTTP %d tai /gi/shipping/search" % code in log)
check("log khong lo token", TOK not in log and SVC not in log)
check("log khong Traceback", "Traceback" not in log)

# ---------------------------------------------------------------- 2. 401/403/601 + MES 200: y het ban goc
chon_cu = [c[0] for c in CA if c[3] in ("quyen", "ok") and c[5]]  # B111: ca khong token da kiem o tren
chon_ok = {c[0] for c in CA if c[3] == "ok"}
tmp = tempfile.mkdtemp(prefix="b93_goc_")
try:
    g = subprocess.run(["git", "-C", os.path.dirname(BACKEND), "archive", GOC, "Backend"], capture_output=True, timeout=120)
    ok_goc = g.returncode == 0 and g.stdout
    check("tao duoc ban %s de so (git archive)" % GOC, bool(ok_goc))
    if ok_goc:
        with tarfile.open(fileobj=io.BytesIO(g.stdout)) as tf:
            tf.extractall(tmp, filter="data")
        out_cu, _ = chay_probe(os.path.join(tmp, "Backend"), chon_cu)
        kq_cu = out_cu.get("kq") or {}
        check("ban %s tra du %d ca (duoc %d)" % (GOC, len(chon_cu), len(kq_cu)), len(kq_cu) == len(chon_cu))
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
            # B98+B101 (co chu y): MES 200 co du lieu -> mo dau bang dong khung; bo khung roi so y het ban goc
            if ten in chon_ok:
                check("%s: co dong khung (B98)" % ten, co_khung(moi.get("chat_text")))
                _loc = next(c[2] for c in CA if c[0] == ten)
                _ln = loi_nhan_v5(moi.get("raw") or "", _loc)
                check("%s: nhan cot / link theo %s (BAI 56 v5) %s" % (ten, _loc, _ln[:3]), not _ln)
            # BAI56 (yeu cau: "day du vi/en/ko"): ban goc tra cau ko bang TIENG ANH (khuyet ban dich). Nay nhanh quyen/loi
            # o ko phai ra tieng Han; vi/en van y het ban goc. Ca ko chi con kiem: co Hangul, khong lo token, hinh dang body.
            if "_ko_" in ten and ten not in chon_ok:
                check("%s: ko -> cau tieng Han (BAI56, ban goc tra tieng Anh)" % ten,
                      bool(re.search("[\uac00-\ud7a3]", moi.get("chat_text") or "")))
                # GS E554: the whole 'intent' key is dropped on both sides (see chuan()).
                check("%s: ko body khac ban goc chi o cau (cung khoa)" % ten,
                      sorted(k for k in strip_answer_locale(json.loads(moi.get("raw") or "{}"))[0].keys() if k != "intent")
                      == sorted(k for k in (json.loads(cu.get("raw") or "{}")).keys() if k != "intent"))
            elif ten in chon_ok:
                # E172 (duong phieu prod): body cu chia theo thang, body moi dung chieu mac dinh.
                # Khang dinh tuong minh thay vi so nguyen body voi ban cu; phan con lai van so qua map.
                check("%s: chat_text (bo khung) nhu %s" % (ten, GOC), bo_khung(moi.get("chat_text")) == cu.get("chat_text"))
                _body = json.loads(moi.get("raw") or "{}")
                _dec = _body.get("decision") or {}
                _loai = next(c[1] for c in CA if c[0] == ten)
                _loc = next(c[2] for c in CA if c[0] == ten)
                check("%s: template mac dinh cua cong cu (E172, doc tu cau hinh)" % ten,
                      _dec.get("template_id") == _template_mac_dinh(_dec.get("entity")))
                check("%s: khong chia_theo (group_by None, E172)" % ten, _dec.get("group_by") is None)
                _is_receipt = str(_dec.get("template_id") or "").startswith("wh.gr") or (
                    isinstance(_dec.get("fixed_params"), dict) and _dec["fixed_params"].get("view") == "gr")
                if _is_receipt:
                    check("%s: decision.provides co unreceived_docs (E264, ghim)" % ten,
                          "unreceived_docs" in (_dec.get("provides") or []))
                _bang = [bl for bl in (_body.get("blocks") or [])
                         if isinstance(bl, dict) and bl.get("type") == "table"]
                check("%s: bang mac dinh co dung 1 khoi table" % ten, len(_bang) == 1)
                if _bang:
                    check("%s: cot bang o chieu mac dinh (E172)" % ten,
                          [c.get("key") for c in _bang[0].get("columns", [])] == _cot_ok(_loai))
                    check("%s: hang bang tinh tu fixture MES (%d dong/nhom, E172)" % (ten, _FIXTURE_ROWS),
                          _sap_hang(_bang[0].get("rows", [])) == _sap_hang(_hang_ok(_loai, _loc)))
                    _src = [bl for bl in (_body.get("blocks") or []) if isinstance(bl, dict) and bl.get("type") == "source"]
                    check("%s: source coverage.row_count = so hang bang (E172)" % ten,
                          len(_src) == 1 and (_src[0].get("coverage") or {}).get("row_count")
                          == len(_hang_ok(_loai, _loc)))
                _moi_map, _cu_map = _bo_chieu_cap(chuan(moi.get("raw") or ""), chuan(cu.get("raw") or ""))
                check("%s: phan con lai cua body nhu %s (qua map, tru phan phu thuoc chieu)" % (ten, GOC),
                      _moi_map == _cu_map)
            else:
                check("%s: chat_text (bo khung) nhu %s" % (ten, GOC), bo_khung(moi.get("chat_text")) == cu.get("chat_text"))
                check("%s: body (bo session_id/request_id/khung) nhu %s" % (ten, GOC),
                      chuan(moi.get("raw") or "") == chuan(cu.get("raw") or ""))
            # HOA-e470fff: phan B106 them (khoi text + text_ref) phai CO va dung: notice giu nguyen ma / cau, khoi text dung truoc
            if ten not in chon_ok:
                check("%s: khoi text B106 ton tai, text_ref dung, cau = message" % ten,
                      not loi_khoi_text_b106(moi.get("raw") or ""))
            if "_ko_" in ten and ten not in chon_ok:
                check("%s: ko tin luu = chat_text (BAI56)" % ten,
                      [bo_khung(x.get("content")) for x in (moi.get("luu") or [])] == [bo_khung(moi.get("chat_text"))])
            elif ten == "nhap_ko_ok_user":
                # E172 (duong phieu prod): tin luu tren duong ok la tom tat so hang (app.py:5943
                # luu 'Retrieved N records', khong phai chat_text). E759: the ko ticket now
                # carries loai_nhap=mua like vi/en, so the default view has 1 row group and
                # the saved text is 'Retrieved 1 records' (was 2 groups / 2 records scopeless).
                # Khoa: neu do vi ly do khac chieu (khong phai so hang) thi check nay chi dung cho do.
                _luu_ko = moi.get("luu") or []
                check("nhap_ko_ok_user: luu dung 1 tin assistant, noi dung theo so hang mac dinh (E172)",
                      len(_luu_ko) == 1 and _luu_ko[0].get("content") == "Retrieved %d records" % len(_hang_ok("nhap", "ko")))
            else:
                check("%s: tin luu (bo khung) nhu %s" % (ten, GOC),
                      [dict(x, content=bo_khung(x.get("content"))) if isinstance(x, dict) else x
                       for x in (moi.get("luu") or [])] == cu.get("luu"))
        # ban goc that su 500 o ca 599 (tai hien B93)
        out_599, _ = chay_probe(os.path.join(tmp, "Backend"), ["xuat_vi_h599_user"])
        check("ban %s: MES 599 -> 500 (tai hien loi)" % GOC,
              ((out_599.get("kq") or {}).get("xuat_vi_h599_user") or {}).get("http") == 500)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

for ten in chon_cu:
    v = kq.get(ten) or {}
    if "_ok_" in ten:
        check("%s: MES 200 khong co error" % ten, v.get("error") is None)
    else:
        check("%s: quyen di nhanh cu (khong mes_http_error)" % ten,
              v.get("error") in ("no_permission", "mes_unauthorized"))

# ---------------------------------------------------------------- 3. mes_gateway.request that gan ma + URL
os.environ["REDIS_ENABLED"] = "false"
sys.path.insert(0, BACKEND)
import httpx  # noqa: E402
from app.adapters import mes_gateway  # noqa: E402

_goc_client = httpx.AsyncClient


def _client_gia(*a, **kw):
    kw.pop("transport", None)
    return _goc_client(*a, transport=httpx.MockTransport(
        lambda req: httpx.Response(int(req.url.params.get("ma", "200")), text='{"statusCode":"x"}')), **kw)


httpx.AsyncClient = _client_gia
try:
    for ma in (404, 502, 599):
        mes_gateway._mem_cache.clear()
        resp = _dv_run(mes_gateway.request("GET", "http://mes.invalid/api/rest/v1/gi/shipping/search",
                                               params={"ma": ma, "token": TOK}, headers={"Authorization": "Bearer " + TOK}))
        try:
            resp.raise_for_status()
            check("gateway %d: raise_for_status nem loi" % ma, False)
        except httpx.HTTPStatusError as e:
            check("gateway %d: response.status_code" % ma, e.response is not None and e.response.status_code == ma)
            check("gateway %d: request.url.path" % ma, e.request.url.path == "/api/rest/v1/gi/shipping/search")
            check("gateway %d: URL khong co query/token" % ma, TOK not in str(e.request.url) and "?" not in str(e.request.url))
            check("gateway %d: thong diep giu 'status N'" % ma, str(e) == "status %d" % ma)
    ok = _dv_run(mes_gateway.request("GET", "http://mes.invalid/x", params={"ma": 200}))
    try:
        ok.raise_for_status()
        check("gateway 200: khong nem", True)
    except httpx.HTTPStatusError:
        check("gateway 200: khong nem", False)
    # CachedResponse goi kieu cu (2 tham so, khong URL) van nem HTTPStatusError co ma
    try:
        mes_gateway.CachedResponse(503, "{}").raise_for_status()
        check("CachedResponse cu 503 nem", False)
    except httpx.HTTPStatusError as e:
        check("CachedResponse cu 503: status_code", e.response.status_code == 503)
finally:
    httpx.AsyncClient = _goc_client

print("%s — %d loi / %d ca" % ("DAT" if not fails else "HONG", fails, total))
sys.exit(1 if fails else 0)
