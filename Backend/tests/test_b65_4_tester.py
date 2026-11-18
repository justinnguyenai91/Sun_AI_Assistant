# -*- coding: utf-8 -*-
"""B65-4 tester: ca co tinh lam hong (offline, Groq / MES / Redis / DB gia) + dot bien trong bo nho.

Dung lai ham dung san (Groq/Ctx/Planner/ask...) cua test_dinh_tuyen_chung.py bang cach nap phan truoc dong
chay chinh. Khong ghi / xoa file nao.
Chay: python tests/test_b65_4_tester.py (tu Backend).
"""
import os as _os_ga, sys as _sys_ga  # B111-t1: helper goi /analyze (tests/_goi_analyze.py)
_sys_ga.path.insert(0, _os_ga.path.dirname(_os_ga.path.abspath(__file__)))
from _goi_analyze import goi_analyze  # noqa: E402
import json
import os
import sys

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
Groq = NS["Groq"]
BatLog = NS["BatLog"]
dt = NS["dt"]
NC_SX = NS["NC_SX"]
TIN_1 = NS["TIN_1"]
TIN_2 = NS["TIN_2"]
API_KEY = NS["API_KEY"]
fails = 0
total = 0


def check(name, cond):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def _intent(b):
    return (b or {}).get("intent") or {}


def _ticket(**fields):
    """DO-SAN (GS E489, 1B.5/E509): build a raw one-brain ticket, returned as the fake LLM's JSON string.

    A dict chat plan cannot carry the factory span: _phieu drops a chat plan's frame and to_ticket rejects it, so the fake LLM returns the ticket JSON itself, as a real LLM would.
    """
    t = {"loai_cau": "ngoai_pham_vi", "cong_cu": "", "chi_so": [], "y_dinh": "", "nha_may": "",
         "nha_may_nguyen_van": "",
         "thoi_gian": {"kieu": "khong_co", "nguyen_van": "", "don_vi": "", "vi_tri": "",
                        "so_nguyen_van": "", "ngay_nguyen_van": "", "thang_nguyen_van": "",
                        "nam_nguyen_van": "", "bat_dau": "", "ket_thuc": "",
                        "gio_bat_dau_nguyen_van": "", "gio_ket_thuc_nguyen_van": "",
                        "ca_nguyen_van": "", "tu_nguyen_van": "", "den_nguyen_van": ""},
         "doi_tuong": [], "pham_vi": [], "chia_theo": [],
         "sap_xep": {"chieu": "", "so_luong_nguyen_van": ""},
         "phep_tinh": {"loai": "", "muc_tieu_nguyen_van": ""},
         "hien_thi": {"ten_ma": "", "bieu_do": "", "an_cot": []},
         "tham_chieu": "khong", "thieu": [], "nguong": {"che_do": "", "nguyen_van": []},
         "chua_hieu": []}
    t.update(fields)
    return json.dumps(t, ensure_ascii=False)


def ca():
    c = TestClient(appmod.app, raise_server_exceptions=False)
    bang = [{"lineCode": "L1", "qty": 100}]
    # T1 khong khoa API -> 401, khong ton luot select / Groq
    Groq.goi = 0
    Groq.plan = {"kind": "chat"}
    r = goi_analyze(c, "/analyze", json={"input": TIN_2, "context": {"mesToken": "token-test-b111-gia", "session_id": "t1"}})
    check("T1 khong khoa API -> 401/403, 0 luot select (%s, goi=%s)" % (r.status_code, Groq.goi),
          r.status_code in (401, 403) and Groq.goi == 0)
    # T2 token MES: tuyen data thieu token -> 502 nhu cu; chat / about_result khong can; khong lo MES
    tok = {k: os.environ.pop(k, None) for k in ("EXTERNAL_API_TOKEN", "MES_API_TOKEN")}
    try:
        code, b = ask(c, "sản lượng hôm nay", {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}, "t2a")
        # B111 (luat B1): /analyze khong con dung token dich vu (env) -> thieu token dich vu KHONG con anh huong luot
        # co token nguoi hoi (ask gui mesToken gia). Truoc B111: khong token nguoi hoi + thieu env -> 502
        # mes_missing_access_token; nay khong token nguoi hoi -> mes_login_required (test_b111_khong_token).
        check("T2a data, thieu token dich vu env, co token nguoi hoi -> 200 khong loi token (%s %s)"
              % (code, b.get("error")), code == 200 and b.get("error") != "mes_missing_access_token")
        code, b = ask(c, "sản lượng hôm nay", None, "t2b")
        check("T2b chon None, cau data, thieu token dich vu env -> 200 (%s)" % code, code == 200)
        code, b = ask(c, "cảm ơn nhé", {"kind": "chat"}, "t2c", saved=NC_SX)
        check("T2c chat khong token -> 200, 0 MES, 0 planner (%s)" % code,
              code == 200 and Dem.mes == 0 and not Planner.requests and _intent(b).get("tuyen") == "chat")
        code, b = ask(c, TIN_2, {"kind": "about_result"}, "t2d", saved=NC_SX, bang=bang)
        check("T2d about_result khong token -> 200 chi dung bang cu (%s)" % code,
              code == 200 and Dem.mes == 0 and not Planner.requests)
        txt = str(b)
        check("T2e khong lo token / khoa trong phan hoi", "tokB65-4" not in txt and API_KEY not in txt)
    finally:
        for k, v in tok.items():
            if v is not None:
                os.environ[k] = v
    # T3 gop y o phien moi, chua co bang
    code, b = ask(c, TIN_2, {"kind": "about_result"}, "t3")
    check("T3 gop y phien moi khong bang -> 200 chat, 0 planner, khong cho intent.gop_y (%s %s)" % (code, _intent(b)),
          code == 200 and not Planner.requests and _intent(b).get("gop_y") is not True)
    # T4 dau vao cuc doan khong 500
    for cau in ("a" * 20000, "\ud800", "😀" * 500, "'; DROP TABLE x;--", "<script>alert(1)</script>", "31/12 sang 01/01 thi sao?"):
        for plan in ({"kind": "chat"}, {"kind": "about_result"}, None, "{x", {"kind": "data"}, {"kind": "data", "tool": "khong_co"}):
            try:
                code, b = ask(c, cau, plan, "t4", saved=NC_SX, bang=bang)
            except Exception as e:  # noqa: BLE001
                code = type(e).__name__
            check("T4 cau %r plan %r khong 5xx (%s)" % (cau[:10], plan, code), code in (200, 400, 413, 422, 502))
    # T5 (B65-4d doi co chu dich, H1859): chon=chat + phien co bang DJVN + cau neu nha may khac -> E5 -> planner.
    # Ban B65-4 khoa "chat 0 MES" = dung hanh vi loi ("thế còn TMS ?" bi hieu la Transportation).
    # DO-SAN (GS E489, 1B.5/E509): the fake chat ticket names TMS in its frame (nha_may_nguyen_van), so E5 routes it to the planner instead of answering as chat.
    code, b = ask(c, "thế còn TMS?", _ticket(nha_may_nguyen_van="TMS"), "t5", saved=dict(NC_SX, factory_code="DJVN"), bang=bang)
    check("T5 'the con TMS' chon chat tren bang DJVN -> planner (%s)" % _intent(b),
          code == 200 and len(Planner.requests) >= 1)
    # Cung nha may voi bang dang xem -> khong co gi moi, giu chat
    code, b = ask(c, "thế còn TMS?", {"kind": "chat"}, "t5b", saved=NC_SX, bang=bang)
    check("T5b 'the con TMS' tren bang TMS -> chat 0 MES (%s)" % _intent(b),
          code == 200 and Dem.mes == 0 and not Planner.requests)
    # T6 chon data nhung nha may khac phien (DJVN) -> request toi planner mang dung factory chon, khong rong
    code, b = ask(c, "sản lượng DJVN hôm nay", {"kind": "data", "tool": "san_luong", "args": {"factory": "DJVN"}}, "t6")
    check("T6 data DJVN -> planner (%s)" % code, code == 200 and len(Planner.requests) >= 1)
    # T7 gop_y chi khi mode chat: kind chat khong bao gio gop_y
    code, b = ask(c, TIN_2, {"kind": "chat"}, "t7", saved=NC_SX, bang=bang)
    check("T7 chat khong gop_y", _intent(b).get("gop_y") is not True)
    # T8 E4/E5 (GS E509/E510): a ticket naming a new dimension (model) the prior table lacks is demoted to data/planner; a ticket with no such field stays about_result.
    nc_model = dict(NC_SX, last_group_by=["line"])
    _ticket_model = {"chia_theo": ["model"], "tham_chieu": "cau_truoc", "chi_so": ["actual_production_qty"]}
    for k in ("about_result", "chat"):
        _plan_t8 = _ticket(loai_cau="ve_ket_qua", **_ticket_model) if k == "about_result" else _ticket(**_ticket_model)
        code, b = ask(c, "theo model thì sao?", _plan_t8, "t8" + k, saved=nc_model, bang=bang)
        check("T8 E4/E5 %s + model -> planner (%s)" % (k, code), code == 200 and len(Planner.requests) >= 1)
    code, b = ask(c, "theo model thì sao?",
                  _ticket(loai_cau="ve_ket_qua", **_ticket_model), "t8d", saved=nc_model, bang=bang)
    _tp8 = (Planner.requests[-1] if Planner.requests else {}).get("_tool_plan") or {}
    _tp8_args = _tp8.get("args") or {}
    check("T8d about_result + model -> data san_luong [line, model] (%s)" % _tp8,
          code == 200 and _tp8.get("tool") == "san_luong" and _tp8_args.get("group_by") == ["line", "model"]
          and _tp8_args.get("factory") == "FAC01"
          and _tp8_args.get("from") == nc_model["last_time_from"]
          and _tp8_args.get("to") == nc_model["last_time_to"])
    code, b = ask(c, "theo model thì sao?", _ticket(loai_cau="ve_ket_qua"), "t8c", saved=nc_model, bang=bang)
    check("T8c phieu khong du truong -> giu about_result, 0 planner (%s)" % code,
          code == 200 and not Planner.requests and _intent(b).get("tuyen") == "about_result")
    # T9 tin 13/10 theo 3 duong lien tiep cung phien khong ro ri sang MES
    for p in ({"kind": "chat"}, {"kind": "about_result"}):
        code, b = ask(c, TIN_2, p, "t9", saved=NC_SX, bang=bang)
        check("T9 tin 13/10 %s: 0 MES 0 planner" % p["kind"], Dem.mes == 0 and not Planner.requests)
    # GS E521(3): no ticket -> llm_busy, never planner/chat by raw text
    code, b = ask(c, TIN_2, None, "t9n", saved=NC_SX, bang=bang)
    check("T9n tin 13/10 chon None -> llm_busy, 0 planner, 0 MES (%s)" % _intent(b),
          code == 200 and not Planner.requests and Dem.mes == 0 and _intent(b).get("source") == "llm_busy")
    # T9b GS E521(3): a ticket decides (data -> planner, chat -> chat); no ticket -> llm_busy.
    # At least one case per group in each of vi / en / ko (question language; the fake selector
    # fails with a busy error for the None group, as a Groq 429 would).
    _t9_data = {"kind": "data", "tool": "san_luong", "args": {"factory": "TMS"}}
    for _lang, _q_data, _q_chat, _q_none in (
            ("vi", TIN_1, TIN_2, TIN_2),
            ("en", "production today", "hello, who are you?", "how many stops today?"),
            ("ko", "\uc624\ub298 \uc0dd\uc0b0\ub7c9", "\uc548\ub155\ud558\uc138\uc694", "\uc624\ub298 \uc0dd\uc0b0\ub7c9")):
        code, b = ask(c, _q_data, dict(_t9_data), "t9b-data-" + _lang, saved=NC_SX, bang=bang)
        check("T9b %s phieu data -> planner (%s)" % (_lang, code), code == 200 and len(Planner.requests) >= 1)
        code, b = ask(c, _q_chat, {"kind": "chat"}, "t9b-chat-" + _lang, saved=NC_SX, bang=bang)
        check("T9b %s phieu chat -> chat, 0 planner, 0 MES (%s)" % (_lang, _intent(b)),
              code == 200 and not Planner.requests and Dem.mes == 0 and _intent(b).get("tuyen") == "chat")
        code, b = ask(c, _q_none, None, "t9b-none-" + _lang, saved=NC_SX, bang=bang)
        check("T9b %s khong phieu -> llm_busy, 0 planner, 0 MES (%s)" % (_lang, _intent(b)),
              code == 200 and not Planner.requests and Dem.mes == 0 and _intent(b).get("source") == "llm_busy")


def dot_bien():
    """Doi hanh vi trong bo nho: bo test cua coder phai bat. Tra so dot bien bi bat."""
    import copy
    bat = 0
    # HAM-CHET V3A (GS E516): dt.hoi_so was removed (gop_y comes only from the turn frame);
    # the old M2/M3 mutations targeted that deleted function and are retired with it.
    muts = {
        "M1 _kind luon None (bo chon khong con quyet)": lambda: setattr(dt, "_kind", lambda chon: None),
    }
    saved = {"_kind": dt._kind}
    out = {}
    for ten, f in muts.items():
        f()
        try:
            # chay phan A + D cua coder trong ns rieng, dem so SAI
            import io
            import contextlib
            buf = io.StringIO()
            ns = dict(NS)
            ns["fails"] = 0
            ns["total"] = 0
            with contextlib.redirect_stdout(buf):
                for ph in ("phan_a", "phan_d"):
                    try:
                        ns[ph]()
                    except Exception:  # noqa: BLE001
                        ns["fails"] += 1
            sai = buf.getvalue().count("SAI ") + ns["fails"]
        finally:
            for k, v in saved.items():
                setattr(dt, k, v)
        out[ten] = sai
        bat += 1 if sai else 0
    return bat, out


import io as _io
sys.stdout = _io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8") if not isinstance(sys.stdout, _io.TextIOWrapper) else sys.stdout
install()
try:
    ca()
    bat, out = dot_bien()
finally:
    restore()
for k, v in out.items():
    print("  dot bien %s -> %d SAI" % (k, v))
check("DB moi dot bien phai bi bo test cua coder bat (%d/%d)" % (bat, len(out)), bat == len(out))
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
