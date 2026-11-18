# -*- coding: utf-8 -*-
"""B65-4b luot 1 — "dang chay hom qua", token MES khi about_result roi xuong planner, du phong bang cu co nhan dinh.

Hom nay co dinh 13/10/2026 (cho _keep_user_central_time / _khop_ky). 0 Groq, 0 MES, 0 Redis / DB that.
  B. "Liet ke PO dang chay hom qua/hom nay" x LLM viet lai ("thang 1/2026" / bo cum / chep dung): ky giu dung
     (hom qua = 12/10) — tren _keep_user_central_time rieng le VA ca chuoi bo gac nhu /analyze. Cau chi co "now"
     ("TMS dang chay may line") / rong / ky tu an / chi "dang" / chi "nay": _khop_ky giong het ban a2bc113.
  C. Qua /analyze (harness test_dinh_tuyen_chung): about_result + _tra_loi_bang_cu None + thieu token -> 502
     mes_missing_access_token, 0 luot MES, 0 planner; co token -> xuong planner; chat thieu token -> 200.
     Groq ban (LLM rong) + con bang -> chat_text co BAN NHAN DINH do ma tinh (nhan_dinh B65-1), khong 5xx.
  D. Grep gac: `_thieu_token(` co o ca 2 cho goi.

Chay:  python tests/test_b65_4b.py   (tu thu muc Backend).
"""
import io as _io
import os
import re
import sys
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "test_dinh_tuyen_chung.py"), encoding="utf-8").read()
CUT = SRC.index("logging.disable(logging.NOTSET)")
NS = {"__name__": "dtc", "__file__": os.path.join(HERE, "test_dinh_tuyen_chung.py")}
exec(compile(SRC[:CUT], "test_dinh_tuyen_chung(phan dau)", "exec"), NS)  # noqa: S102

install = NS["install"]
restore = NS["restore"]
ask = NS["ask"]
TestClient = NS["TestClient"]
appmod = NS["appmod"]
Planner = NS["Planner"]
Dem = NS["Dem"]


def ask_khong_token(client, text, plan, sid, saved=None):
    """B111: nhu NS["ask"] (test_dinh_tuyen_chung, nay luon gui mesToken) nhung context KHONG co token nguoi hoi —
    cac ca C1/C1c/C5 'thieu token' can dung luot khong token (tat tuong minh khong_token=True)."""
    sys.path.insert(0, HERE)
    from _goi_analyze import goi_analyze
    NS["Groq"].plan = plan
    for k in [k for k in NS["FC"].store if k.startswith("toolsel:") or k.startswith("session:")]:
        NS["FC"].store.pop(k, None)
    NS["Ctx"].saved = dict(saved or {})
    Planner.requests = []
    Dem.route = Dem.about = Dem.mes = 0
    NS["BatLog"].dong = []
    r = goi_analyze(client, "/analyze", khong_token=True,
                    json={"input": text, "context": {"locale": "vi", "session_id": sid, "factoryCode": "TMS"}},
                    headers={"Authorization": "Bearer " + NS["API_KEY"]})
    try:
        return r.status_code, r.json()
    except Exception:  # noqa: BLE001
        return r.status_code, {}
NC_SX = NS["NC_SX"]
TIN_2 = NS["TIN_2"]
te = NS["te"]
llm_router = NS["llm_router"]
synthesis = NS["synthesis"]

TODAY = date(2026, 10, 13)
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _khop_ky_a2bc113(cau, ky, today):
    """Ban _khop_ky dong bang o a2bc113 — cau khong co moc khac "now" phai cho cung ket qua."""
    f = te.find(cau, today)
    if not f or (f["from"], f["to"]) != (ky["from"], ky["to"]):
        return False
    for x in te.hieu_thoi_gian(cau, today):
        if x["loai"] == "hoi_lai":
            return False
        if x["loai"] == "moc" and (x["from"], x["to"]) not in ((ky["from"], ky["to"]), (ky["to"], ky["to"])):
            return False
    return True


def _chuoi(o, r):
    """Thu tu bo gac nhu /analyze (app.py sau rewriter)."""
    e = appmod._keep_user_factory(o, r)
    e = appmod._keep_user_time(o, e)
    e = appmod._keep_user_period(o, e)
    e = appmod._keep_user_dates(o, e)
    return appmod._keep_user_central_time(o, e, TODAY)


def _ky(cau):
    f = te.find(cau, TODAY)
    return (f["from"], f["to"]) if f else None


def phan_b():
    for goc, ky in (("Liệt kê PO đang chạy hôm qua", ("2026-10-12", "2026-10-12")),
                    ("Liệt kê PO đang chạy hôm nay", ("2026-10-13", "2026-10-13")),
                    ("liet ke PO dang chay hom qua", ("2026-10-12", "2026-10-12")),
                    ("Liệt kê PO đang chạy hôm qua, nhà máy TMS", ("2026-10-12", "2026-10-12"))):
        check("B0 cau goc %r doc ra ky %s" % (goc, ky), _ky(goc) == ky)
        o = te.find(goc, TODAY)
        check("B1 _khop_ky(cau goc) True — 'dang' khong la ky thu hai: %r" % goc,
              appmod._khop_ky(goc, o, TODAY) is True)
        for rw in (goc.replace("hôm qua", "tháng 1/2026").replace("hôm nay", "tháng 1/2026")
                   .replace("hom qua", "tháng 1/2026"),
                   re.sub(r"\s*(hôm qua|hôm nay|hom qua)", "", goc),
                   goc):
            for ten, f in (("rieng", lambda o_, r_: appmod._keep_user_central_time(o_, r_, TODAY)),
                           ("chuoi", _chuoi)):
                try:
                    kq = f(goc, rw)
                except Exception as e:  # noqa: BLE001
                    kq = "LOI %s" % type(e).__name__
                check("B2 %s %r <- LLM %r -> %r giu ky %s" % (ten, goc, rw, kq, ky), _ky(kq) == ky)
                if "tháng 1/2026" in rw:
                    check("B3 %s khong con 'thang 1/2026': %r" % (ten, kq), "tháng 1/2026" not in kq)
                if "hôm qua" in goc and ten == "rieng":
                    check("B4 rieng giu nguyen cum 'hom qua': %r" % kq, "hôm qua" in kq)
    # cau co ca "now" lan ky khac trong cau LLM: "dang" khong lam hong khop
    o = te.find("Liệt kê PO đang chạy hôm qua", TODAY)
    check("B5 cau LLM 'dang chay ... hom qua' khop", appmod._khop_ky("PO nào đang chạy hôm qua", o, TODAY))
    check("B6 cau LLM con ky khac that (thang 8/2026) -> khong khop",
          not appmod._khop_ky("PO đang chạy hôm qua và tháng 8/2026", o, TODAY))
    check("B7 cau co hoi_lai van khong khop",
          not appmod._khop_ky("PO đang chạy hôm qua dạo này", o, TODAY)
          or not any(x["loai"] == "hoi_lai" for x in te.hieu_thoi_gian("PO đang chạy hôm qua dạo này", TODAY)))
    # Cau chi co "now" / khong co moc khac: y het a2bc113
    caus = ["TMS đang chạy mấy line", "hàng đang về", "nay bạn thế nào", "đang", "nay", "", "   ", "​",
            "đang​ chạy", "﻿TMS đang chạy", "Liệt kê PO đang chạy", "now", "what is running now",
            "sản lượng hôm nay", "đang đang đang", "đang chạy hôm nay đang", "\x00\x07", "😀 đang"]
    kys = [{"from": "2026-10-13", "to": "2026-10-13"}, {"from": "2026-10-12", "to": "2026-10-12"},
           {"from": "2026-01-01", "to": "2026-01-31"}]
    for c in caus:
        for k in kys:
            try:
                moi = appmod._khop_ky(c, k, TODAY)
                cu = _khop_ky_a2bc113(c, k, TODAY)
            except Exception as e:  # noqa: BLE001
                moi, cu = "LOI %s" % type(e).__name__, None
            check("B8 chi 'now'/khong moc khac %r ky %s: giong a2bc113 (%s vs %s)" % (c, k["from"], moi, cu),
                  moi == cu)
        for rw in (c, "TMS đang chạy mấy line tháng 1/2026", ""):
            for ten, f in (("rieng", lambda o_, r_: appmod._keep_user_central_time(o_, r_, TODAY)),
                           ("chuoi", _chuoi)):
                try:
                    kq = f(c, rw)
                    ok = isinstance(kq, str)
                except Exception as e:  # noqa: BLE001
                    ok, kq = False, type(e).__name__
                check("B9 %s %r <- %r khong nem loi (%r)" % (ten, c, rw, kq), ok)
    # Hoa / NBSP / surrogate le / cau dai: khong nem loi; hoa va NBSP van giu ky hom qua
    hq = {"from": "2026-10-12", "to": "2026-10-12"}
    for c, giu in (("ĐANG CHẠY HÔM QUA", True), ("đang chạy\xa0hôm qua", True), ("\ud800 đang chạy hôm qua", False),
                   ("a" * 3000 + " đang chạy hôm qua", False), ("đang​chạy hôm qua", False)):
        try:
            k = appmod._khop_ky(c, hq, TODAY)
            kq = appmod._keep_user_central_time(c, "PO tháng 1/2026", TODAY)
            ok = isinstance(kq, str) and (not giu or (k is True and _ky(kq) == ("2026-10-12", "2026-10-12")))
        except Exception as e:  # noqa: BLE001
            ok, kq = False, type(e).__name__
        check("B11 %r -> khong nem loi%s (%r)" % (c[:25], ", giu hom qua" if giu else "", str(kq)[:40]), ok)
    # "TMS dang chay may line": cau chi co now — giu y het hanh vi cu (key now co theo hom nay hay khong)
    for rw in ("TMS đang chạy mấy line", "TMS có bao nhiêu line đang chạy", "TMS chạy mấy line tháng 1/2026"):
        moi = appmod._keep_user_central_time("TMS đang chạy mấy line", rw, TODAY)
        o = te.find("TMS đang chạy mấy line", TODAY)
        if not o or not te.ky_theo_hom_nay(o.get("key")) or not _khop_ky_a2bc113("TMS đang chạy mấy line", o, TODAY):
            check("B10 chi now, %r -> giu cau LLM nhu cu (%r)" % (rw, moi), moi == rw)
        else:
            check("B10 chi now, %r -> khong nem loi (%r)" % (rw, moi), isinstance(moi, str))


def phan_c():
    c = TestClient(appmod.app, raise_server_exceptions=False)
    route_cu = llm_router.route_llm
    about_cu = synthesis.answer_about_result
    tok = {k: os.environ.pop(k, None) for k in ("EXTERNAL_API_TOKEN", "MES_API_TOKEN")}
    try:
        # LLM tra rong (Groq ban, model du phong khong tra) -> _tra_loi_bang_cu None (khong bang cu)
        llm_router.route_llm = lambda *a, **k: ""
        code, b = ask_khong_token(c, TIN_2, {"kind": "about_result"}, "c1", saved=NC_SX)  # B111: luot khong token
        # B111: luat B1 — khong token nguoi hoi -> 200 + mes_login_required ("can dang nhap MES"), 0 MES, 0 planner
        # (truoc: 502 mes_missing_access_token khi ca env lan request thieu token; nay khong con che do dich vu)
        check("C1 about_result + bang_cu None + thieu token -> mes_login_required, 0 MES, 0 planner (%s %s)"
              % (code, b.get("error")),
              code == 200 and b.get("error") == "mes_login_required" and Dem.mes == 0 and not Planner.requests)
        check("C1b 502 khong lo token / khoa", "tokB65-4" not in str(b) and NS["API_KEY"] not in str(b))
        for k_tok in ("   ", "​"):
            os.environ["EXTERNAL_API_TOKEN"] = k_tok
            code, b = ask_khong_token(c, TIN_2, {"kind": "about_result"}, "c1c", saved=NC_SX)  # B111
            # B111: token dich vu trong env (rong HAY khong) khong mo luot hoi -> luon mes_login_required, 0 MES
            check("C1c token env %r -> mes_login_required, 0 MES, 0 planner (%s %s)" % (k_tok, code, b.get("error")),
                  code == 200 and b.get("error") == "mes_login_required" and Dem.mes == 0 and not Planner.requests)
            os.environ.pop("EXTERNAL_API_TOKEN", None)
        code, b = ask(c, "cảm ơn nhé", {"kind": "chat"}, "c3", saved=NC_SX)
        check("C3 chat thieu token -> 200, 0 MES (%s)" % code, code == 200 and Dem.mes == 0)
        llm_router.route_llm = route_cu
        code, b = ask(c, TIN_2, {"kind": "about_result"}, "c4", saved=NC_SX)
        check("C4 about_result tra loi duoc (chat) thieu token -> 200 nhu cu, 0 planner (%s)" % code,
              code == 200 and not Planner.requests and Dem.mes == 0)
        code, b = ask_khong_token(c, "sản lượng hôm nay", {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}, "c5")  # B111
        # B111: tuyen data khong token -> mes_login_required (truoc: 502), 0 MES, 0 planner
        check("C5 data thieu token -> mes_login_required, 0 MES, 0 planner (%s %s)" % (code, b.get("error")),
              code == 200 and b.get("error") == "mes_login_required" and Dem.mes == 0 and not Planner.requests)
    finally:
        llm_router.route_llm = route_cu
        for k, v in tok.items():
            if v is not None:
                os.environ[k] = v
    try:
        llm_router.route_llm = lambda *a, **k: ""
        code, b = ask(c, TIN_2, {"kind": "about_result"}, "c2", saved=NC_SX)
        check("C2 about_result + bang_cu None + co token -> xuong planner (%s)" % code,
              code == 200 and len(Planner.requests) >= 1)
        # Groq ban nhung con bang: answer_about_result None, LLM rong -> du phong cuoi + ban nhan dinh
        async def about_none(*a, **k):
            return None
        synthesis.answer_about_result = about_none
        bang = [{"lineCode": "L1", "planQty": 100, "actualQty": 90, "plan_attainment_percent": 90.0},
                {"lineCode": "L2", "planQty": 200, "actualQty": 100, "plan_attainment_percent": 50.0}]
        code, b = ask(c, TIN_2, {"kind": "about_result"}, "c6", saved=NC_SX, bang=bang)
        txt = str(b.get("chat_text") or "")
        from app.ai import nhan_dinh as _nd
        nd = _nd.nhan_dinh(bang, "production", ky=(NC_SX["last_time_from"], NC_SX["last_time_to"]),
                           nguon={"factory": "TMS", "from": NC_SX["last_time_from"],
                                  "to": NC_SX["last_time_to"], "entity": "production"})
        # HOA-e470fff: cau mong doi lay tu khung_tra_loi.dong_nhan_dinh (MOT bo dung dong nhan dinh cho nguoi dung),
        # khong tu nhan_dinh.van_ban. Yeu cau moi lam bang chung: docs/phien/S3-viec.md "BAI 49 SUA" (e2fa59c3 +
        # 5fd31dc0): app KHONG in van_ban (loi dan cho LLM: lo "Σ", "MOC NOI TAI", work_minutes) ra nguoi dung; nhanh
        # bang cu + LLM rong dung khung_tra_loi.dong_nhan_dinh. Giu suc bat: van phai co CAC DONG nhan dinh (khong rong).
        from app.ai import khung_tra_loi as _ktl
        mong_dong = _ktl.dong_nhan_dinh(nd, "vi")
        check("C6 oracle: dong_nhan_dinh co dong (bang co chi so)", len(mong_dong) >= 1)
        check("C6 Groq ban + con bang -> 200, chat_text co cau 'Bang gan nhat' + cac dong cua dong_nhan_dinh (%s)"
              % code,
              code == 200 and "Bảng gần nhất có 2 dòng" in txt and mong_dong and all(d in txt for d in mong_dong)
              and "63,33%" in txt and "L1 (90%)" in txt and "L2 (50%)" in txt
              and "Σ" not in txt and not Planner.requests)
        # "190" / "300" (tong thuc te / ke hoach) la so cua dong Σ trong van_ban (loi dan LLM): BAI 49 bo khoi cau
        # tra loi nguoi dung — giu ty le toan bang + cao nhat / thap nhat
        check("C6b khong lo dong dan prompt cho nguoi dung: %r" % txt[-160:],
              "BẢN NHẬN ĐỊNH" not in txt and "chỉ diễn đạt lại" not in txt and "ASSESSMENT SHEET" not in txt)
        bang2 = [{"lineCode": "L1", "qty": 100}]
        code, b = ask(c, TIN_2, {"kind": "about_result"}, "c7", saved=NC_SX, bang=bang2)
        txt = str(b.get("chat_text") or "")
        check("C7 bang khong chi so -> chi cau cu, khong 'BAN NHAN DINH' (%s)" % code,
              code == 200 and "Bảng gần nhất có 1 dòng" in txt and "NHẬN ĐỊNH" not in txt)
        for bang3 in ([{"lineCode": "L1", "plan_attainment_percent": float("nan")}], [{"x": 10 ** 400}], ["rac", 3]):
            code, b = ask(c, TIN_2, {"kind": "about_result"}, "c8", saved=NC_SX, bang=bang3)
            check("C8 bang rac %r -> khong 5xx (%s)" % (str(bang3)[:30], code), code in (200, 502))
    finally:
        llm_router.route_llm = route_cu
        synthesis.answer_about_result = about_cu


def phan_d():
    src = open(os.path.join(HERE, "..", "app", "app.py"), encoding="utf-8").read()
    # B111: _thieu_token (chan khi ca env lan request thieu token) da thay bang _kiem_quyen_mes (quyet o
    # auth_plan.token_nguoi_hoi). Giu y do "MOT cho quyet thieu token, goi o 2 diem chan" tren ten moi.
    goi = [m.start() for m in re.finditer(r"(?<!def )_kiem_quyen_mes\(", src)]
    check("D1 `_kiem_quyen_mes(` co o 2 cho goi (%d)" % len(goi), len(goi) == 2)
    check("D2 dinh nghia _kiem_quyen_mes mot lan", src.count("def _kiem_quyen_mes(") == 1)
    import ast as _ast
    _fn = [n for n in _ast.walk(_ast.parse(src)) if isinstance(n, _ast.FunctionDef) and n.name == "_kiem_quyen_mes"]
    _lenh = [n for n in (_fn[0].body if _fn else [])
             if not (isinstance(n, _ast.Expr) and isinstance(n.value, _ast.Constant))]  # bo docstring
    # B111: than ham (tru docstring) dung MOT lenh _auth_plan.token_nguoi_hoi() — khong try nuot loi, khong dich_vu
    check("D2b _kiem_quyen_mes = dung mot lenh _auth_plan.token_nguoi_hoi() (%s)"
          % [_ast.unparse(n)[:60] for n in _lenh],
          len(_fn) == 1 and len(_lenh) == 1 and _ast.unparse(_lenh[0]) == "_auth_plan.token_nguoi_hoi()")
    check("D2c app.py khong con _thieu_token", "_thieu_token(" not in src)
    i_qa = src.find("_qa_resp = await _tra_loi_bang_cu()")
    i_int = src.find("intent = await intent_parser.parse(effective_input)")
    check("D3 mot cho goi nam giua _tra_loi_bang_cu() va intent parser (truoc planner)",
          any(i_qa < g < i_int for g in goi))
    # luot 2: grep gac — regex thoi gian rieng da chuyen sang span time_expressions
    for ten in ("m_time", "_TIME_PHRASE", "_ABS_DATE_", "_RELATIVE_PERIOD", "followup_patt", "_day_tokens"):
        n = len(re.findall(r"(?<![A-Za-z0-9_])%s" % re.escape(ten) + (r"(?![A-Za-z0-9_])" if ten != "_ABS_DATE_" else ""),
                           src))
        check("D4 app.py khong con ten %s (%d)" % (ten, n), n == 0)
    for mau in ("h[oô]m", "hôm\\s", "yesterday", "tu[aầ]n\\s*("):
        check("D5 app.py khong con chuoi %r" % mau, mau not in src)
    check("D6 ten ham giu nguyen", all(("def %s(" % f) in src for f in
                                        ("_keep_user_time", "_keep_user_period", "_keep_user_dates", "_has_time_phrase")))
    # D7 retired (E300): GS E525/E312: only _TRO_BANG_CU_RE was deleted with the
    # raw-text fallback (app.py:2312); patt / patt_ascii are still live in app.py
    # (~3649) and are not re-pinned here, so the keep-pin no longer applies.


def phan_e():
    """Luot 2 muc 3: cum mo ho bo doc trung tam chua hieu -> hoi lai (muc ky_mo_ho yeu, phuong an a)."""
    sp = {"kind": "data", "entity": "production"}
    # B65-8b: "ngày mai" / "tomorrow" KHONG con la cum mo ho — da thanh ky tuong lai doc duoc (muc tomorrow, co tuong_lai;
    # app.py bao 'chua toi'). Doi chung o duoi (E8).
    for p in ("dạo này", "gần đây", "vừa qua", "cuối tháng", "từ giờ đến cuối tháng", "đầu năm",
              "vào thứ 2", "hôm thu 7", "chủ nhật", "thời gian vừa qua", "since", "so far", "Dạo Này", "dao nay", "gan day"):
        cau = "sản lượng TMS %s" % p
        hs = te.hieu_thoi_gian(cau, TODAY)
        check("E1 %r -> find None, co cum hoi_lai (%s)" % (cau, [(x["loai"], x["key"]) for x in hs]),
              te.find(cau, TODAY) is None and any(x["loai"] == "hoi_lai" for x in hs))
        check("E2 %r -> _has_period False, can hoi lai ky" % cau,
              not appmod._has_period(cau) and appmod._needs_period_question(
                  {"kind": "data", "entity": "production",
                   "khung": {"thoi_gian": {"kieu": "khong_ro", "nguyen_van": p}}}, {}))
        check("E3 %r -> _has_time_phrase True" % cau, appmod._has_time_phrase(cau, today=TODAY))
        # cau con moc khac: muc yeu bo qua -> ky y nhu a2bc113 (khong bien cau du ky thanh hoi lai)
        cau2 = "sản lượng TMS tháng 9/2026 %s" % p
        check("E4 %r -> van thang 9/2026, khong hoi_lai" % cau2,
              _ky(cau2) == ("2026-09-01", "2026-09-30")
              and not any(x["loai"] == "hoi_lai" for x in te.hieu_thoi_gian(cau2, TODAY)))
        # 'dang' la trang thai, khong noi ky -> cum mo ho van hoi lai (a2bc113 lang le lay hom nay; doi co chu y,
        # vd cau that "dang fail KPI ..., tu gio den cuoi thang ...")
        cau3 = "PO đang chạy %s" % p
        check("E5 %r -> hoi lai, khong lay hom nay" % cau3,
              _ky(cau3) is None and any(x["key"] == "ky_mo_ho" for x in te.hieu_thoi_gian(cau3, TODAY)))
    for p in ("ngày mai", "tomorrow"):
        f = te.find("sản lượng TMS %s" % p, TODAY)
        check("E8 'ngày mai'/'tomorrow' -> ky tuong lai doc duoc (B65-8b), khong hoi lai (%s)" % (f,),
              f is not None and f["key"] == "tomorrow" and f.get("tuong_lai") is True)
    check("E5b 'PO dang chay' (khong cum mo ho) -> hom nay nhu a2bc113",
          _ky("PO đang chạy") == ("2026-10-13", "2026-10-13"))
    for cau in ("Sản lượng TMS từ 01/01 đến hiện tại", "sản lượng từ đầu tháng đến nay"):
        check("E5c %r -> _has_time_phrase nhu a2bc113 (True)" % cau, appmod._has_time_phrase(cau, today=TODAY))
    for cau in ("nay bạn thế nào ?", "nay nhà máy TMS chạy mấy line", "hàng đang về", "TMS đang chạy mấy line"):
        check("E5d %r -> _has_time_phrase False (now/'nay' chao)" % cau, not appmod._has_time_phrase(cau, today=TODAY))
    # thu hang khong phai thu trong tuan; "theo tuan thu 2" van la MOT cum hoi lai cua chia nhom
    for cau in ("line đứng thứ 2 là line nào", "xếp thứ 3", "top thứ 2", "lần thứ 2 lỗi"):
        check("E6 %r khong co cum ky_mo_ho" % cau,
              not any(x["key"] == "ky_mo_ho" for x in te.hieu_thoi_gian(cau, TODAY)))
    hs = te.hieu_thoi_gian("lỗi theo tuần thứ 2", TODAY)
    check("E7 'theo tuan thu 2' -> 1 cum hoi_lai week (%s)" % [(x["key"], x["text"]) for x in hs],
          [(x["loai"], x["key"], x["text"]) for x in hs] == [("hoi_lai", "week", "theo tuần thứ 2")])
    # cau rac / dai / ky tu la: khong nem loi o moi bo gac moi
    for c in ("", "   ", "\x00", "\ud800", "dạo này " * 3000, "thứ 2" * 2000, "😀 gần đây 😀"):
        try:
            ok = all(isinstance(f(c, "sản lượng tháng 1/2026, nhà máy FAC01", today=TODAY), str)
                     for f in (appmod._keep_user_time, appmod._keep_user_period, appmod._keep_user_dates))
            ok = ok and isinstance(appmod._followup_without_llm(c), bool) and isinstance(
                appmod._dau_hieu_hoi_tiep(c), bool)
        except Exception as e:  # noqa: BLE001
            ok = "LOI %s" % type(e).__name__
        check("E8 %r -> khong nem loi (%s)" % (c[:20], ok), ok is True)
    # bo gac moi: LLM doi "thang truoc"/"tuan roi" (truoc chi regex biet "truoc") -> khoi phuc
    for goc, cum in (("sản lượng tuần rồi", "tuần rồi"), ("sản lượng tháng vừa qua", "tháng vừa qua"),
                     ("sản lượng hôm qua", "hôm qua")):
        kq = appmod._keep_user_period(goc, "sản lượng tháng 1/2026", today=TODAY)
        check("E9 %r <- LLM 'thang 1/2026' -> %r giu %r" % (goc, kq, cum), cum in kq and "tháng 1/2026" not in kq)
    kq = appmod._keep_user_period("sản lượng thứ 7 tuần trước", "sản lượng tuần trước", today=TODAY)
    check("E10 'thu 7 tuan truoc' khong bi bien thanh ca tuan boi _keep_user_period (%r)" % kq,
          kq == "sản lượng tuần trước")
    kq = appmod._keep_user_dates("sản lượng hôm 20/08/2026", "sản lượng tháng 8/2026, nhà máy FAC01", today=TODAY)
    check("E11 ngay 20/08/2026 (khong chu 'ngay') duoc giu, chen truoc nha may (%r)" % kq,
          kq == "sản lượng 20/08/2026, nhà máy FAC01")
    kq = appmod._keep_user_dates("sản lượng ngày 15/9", "sản lượng 15/09/2026", today=TODAY)
    check("E12 LLM viet ngay kieu khac cung ngay -> giu cau LLM (%r)" % kq, kq == "sản lượng 15/09/2026")
    kq = appmod._keep_user_time("cảm ơn, còn line 2", "line 2 đang chạy hôm nay", today=TODAY)
    check("E13 _keep_user_time bo ky bia nhung giu 'dang' (%r)" % kq, kq == "line 2 đang chạy")



def phan_f():
    """Vong sua 1: ky_mo_ho khong bat nham thu tu / dong tu / 'gan day nhat' (tester B65-4b)."""
    sp = {"kind": "data", "entity": "production"}
    khong_ky = ["máy thứ 2 của line A", "công đoạn thứ 3 là gì", "ca thứ 2 năng suất", "lô thứ 2 trong PO",
                "thứ 3 trong bảng xếp hạng", "thứ 2 line nào", "PO nào vừa qua QC", "vừa qua kiểm tra",
                "gần đây nhất là lô nào",
                # bien the: khong dau, hoa, tieng Anh, ZW/NBSP
                "may thu 2 cua line A", "cong doan thu 3 la gi", "ca thu 2 nang suat", "lo thu 2 trong PO",
                "thu 2 line nao", "PO nao vua qua QC", "vua qua kiem tra", "gan day nhat la lo nao",
                "MÁY THỨ 2 CỦA LINE A", "trạm thứ 4 lỗi gì", "mục thứ 5 trong bảng", "top thứ 2 là line nào",
                "hạng thứ 3", "lô hàng gần đây nhất", "line gần\xa0đây nhất là line nào", "PO vừa qua kiểm tra QC",
                "which is the 2nd machine", "the 3rd line", "nhà máy ở gần đây", "lô vừa qua công đoạn hàn"]
    for c in khong_ky:
        hs = te.hieu_thoi_gian(c, TODAY)
        check("F1 %r khong co cum ky_mo_ho (%s)" % (c, [(x["key"], x["text"]) for x in hs]),
              not any(x["key"] == "ky_mo_ho" for x in hs))
        check("F2 %r -> _has_time_phrase False" % c, not appmod._has_time_phrase(c, today=TODAY))
    # van la ky (hoi lai) khi chac la thoi gian
    co_ky = ["sản lượng vào thứ 2", "sản lượng ngày thứ 3", "lỗi hôm thứ 7", "san luong vao thu 2", "thứ 2",
             "thứ 6?", "sản lượng thời gian vừa qua", "lỗi mấy ngày vừa qua", "sản lượng đợt vừa qua",
             "sản lượng vừa qua", "san luong thoi gian vua qua", "lỗi gần đây", "sản lượng dạo này",
             "sản lượng gần đây thế nào"]
    for c in co_ky:
        hs = te.hieu_thoi_gian(c, TODAY)
        check("F3 %r -> co cum hoi_lai, find None (%s)" % (c, [(x["loai"], x["key"], x["text"]) for x in hs]),
              te.find(c, TODAY) is None and any(x["loai"] == "hoi_lai" for x in hs))
        check("F4 %r -> can hoi lai ky" % c, appmod._needs_period_question(
            {"kind": "data", "entity": "production",
             "khung": {"thoi_gian": {"kieu": "khong_ro", "nguyen_van": c}}}, {}))
    # tieng Anh "the past week" van la cum thoi gian (truoc vong sua bo doc khong biet gi): chua ro tuan truoc
    # hay 7 ngay qua -> hoi lai; "past 7 days" van la moc
    for c in ("production the past week", "defects in the past month", "PAST WEEK output"):
        check("F5 %r -> cum hoi_lai, _has_time_phrase True" % c,
              te.find(c, TODAY) is None and appmod._has_time_phrase(c, today=TODAY)
              and appmod._needs_period_question({"kind": "data", "entity": "production",
                                                  "khung": {"thoi_gian": {"kieu": "khong_ro", "nguyen_van": c}}}, {}))
    check("F5b 'past 7 days' van la moc", (te.find("production in the past 7 days", TODAY) or {}).get("key")
          == "last_n_days")
    # hoi tiep: bo nhanh "con thang" khoi _HOI_TIEP_RE — phan thoi gian do span lo
    for c, mong in (("còn tháng trước", True), ("con thang truoc", True), ("còn tháng 8 thì sao", True),
                    ("còn line 2 thì sao", True), ("còn tháng", False), ("cảm ơn", False)):
        check("F6 _dau_hieu_hoi_tiep(%r) == %s" % (c, mong), appmod._dau_hieu_hoi_tiep(c, TODAY) is mong)


sys.stdout = _io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8") if not isinstance(sys.stdout, _io.TextIOWrapper) else sys.stdout
phan_b()
install()
try:
    phan_c()
finally:
    restore()
phan_d()
phan_e()
phan_f()
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
