# -*- coding: utf-8 -*-
"""B10b-2c tester vong 1 — ca co tinh lam hong cho truy vet trong chat.

Dung lai khung cua tests/test_truy_vet_chat.py (kho gia, Mes gia, TestClient, dem luot LLM): nap phan dinh nghia
(truoc khoi try: install()) roi chay ca RIENG o day. Khong goi Groq / MES / sun_dw / Redis / DB.
Nhom: (1) dinh tuyen: cau thuong co 'lo' / 'nhan' / 'trace', hoi_sau, tra_kho; ma co dau nhay / SQL / rong / dai
(2) do chac: khong noi 'da dung' tran cho canh qua_po; NCC theo vat tu noi ro khong biet lo
(3) nha may: FAC01 khong thay DJVN1 va nguoc lai (ke ca lo trung ten LOTA)
(4) 0 luot LLM tren duong truy vet
(5) index core_98_kg_tt.sql, ghim danh sach cong cu.
Chay: python tests/test_b10b_2c_tester.py (tu thu muc Backend).
"""
import asyncio
import io
import json
import os
import re
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_src = open(os.path.join(BACKEND, "tests", "test_truy_vet_chat.py"), encoding="utf-8").read()
_src = _src[:_src.index("try:\n    install()")]
_src = _src.replace('\nsys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")\n', "\n", 1)  # dong dau tien, cap 0
_src = _src.replace('BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))', "BACKEND = %r" % BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
G = {"__name__": "khung_truy_vet_chat", "__file__": os.path.join(BACKEND, "tests", "test_truy_vet_chat.py")}
exec(compile(_src, "test_truy_vet_chat.py(khung)", "exec"), G)

check, ask, text_of, src, tv_calls, llm0 = G["check"], G["ask"], G["text_of"], G["src"], G["tv_calls"], G["llm0"]
ts, tv, tvs, dw_reader, Kho, Dem, Mes_, rb = G["ts"], G["tv"], G["tvs"], G["dw_reader"], G["Kho"], G["Dem"], G["MES"], G["rb"]
REAL = G["REAL"]


# E138-R5B: truy_vet_plan (doc cau tho) da bi bo. plan() mo phong bo chon dung theo hop dong phieu:
# chi cac cau trong bang viet tay nay moi thanh phieu truy_vet (qua plan_of cua test_truy_vet_chat);
# cau khac -> None (bo chon khong chon truy_vet). Cau co tu loai ro nhung khong ma -> phieu rong.
_B10_PHIEU = {
    "trace nhãn": None, "trace lot": None, "trace LABEL": None, "trace tem nhiệt độ": None,
    "trace serial 123": ("serial", "123", None),
}


def plan(q, ctx=None):
    if q not in _B10_PHIEU:
        return None
    t = _B10_PHIEU[q]
    tk = G["_ticket"](*t, nha_may="TMS") if t else G["_ticket"](nha_may="TMS")
    return G["plan_of"](tk, q)


# ----------------------------------------------------------------------------- 1. dinh tuyen
def dinh_tuyen():
    am = ("lô hàng tháng 9 bao nhiêu lỗi", "nhãn lỗi nào nhiều nhất", "lô 5 tháng 9 lỗi", "lô hàng này lỗi nhiều không",
          "nhãn 2024 là gì", "tem nhãn nào in nhiều nhất tháng 9", "lô nào lỗi nhiều nhất line FC01 tháng 9",
          "which label has the most defects in September 2026", "lot quality trend September 2026",
          "label count by line September 2026", "로트 불량률", "라벨 불량 건수", "nhãn hiệu A123 là gì",
          "tra kho nhãn SP9 tháng 9", "sản lượng lô hàng tháng 9/2026 ở TMS", "tem 12345 in lúc mấy giờ",
          "đúng lô 123 chưa", "dừng ở nhãn 12", "số lô hàng nhập tháng 9", "dùng cho lô nào nhiều nhất")
    for q in am:
        check("AM %r -> None (%s)" % (q, plan(q)), plan(q) is None)
    # Theo de bai: 'trace do am' khong duoc bi bat nham
    check("AM 'trace độ ẩm' khong bi bat (%s)" % plan("trace độ ẩm"), plan("trace độ ẩm") is None)
    check("AM 'trace nhiệt độ lò' khong bi bat (%s)" % plan("trace nhiệt độ lò"), plan("trace nhiệt độ lò") is None)
    # vong 2 (tester): them ca am "trace" da nghia; ca mo ho (trace tem nhiet do -> hoi lai ma) chi ghi nhan, khong tinh SAI
    for q in ("trace lỗi line 3", "trace lỗi line 3 tháng 9", "trace lo 3", "tracer label x", "trace", "trace độ ẩm",
              "trace tần số lò 2", "trace waveform of line FC01"):
        check("AM2 %r -> None (%s)" % (q, plan(q)), plan(q) is None)
    for q in ("trace nhãn", "trace lot", "trace LABEL", "trace tem nhiệt độ"):  # co tu loai ro, khong ma -> hoi lai ma
        p2 = plan(q)
        check("TRACE2 %r -> hoi lai ma (%s)" % (q, p2), p2 is not None and p2.get("missing") == ["ma"])
    p2 = plan("trace serial 123")
    check("TRACE2 'trace serial 123' -> label_no 123 (%s)" % p2, p2 and p2["args"].get("ma") == "123" and not p2.get("missing"))
    # select() dung duong (E138-R5B): mot luot LLM duy nhat (gia bang selector_reply cua khung,
    # da cai o install()) tra phieu; select khong con luat chay truoc LLM cho truy_vet / hoi_sau.
    async def sel(q):
        return await ts.select(q, {}, "vi")
    for q, tool in (("vì sao lỗi line FC01 tháng 9/2026 tăng", "hoi_sau"),
                    ("tại sao dừng máy line FC01 tháng 9/2026 nhiều vậy", "hoi_sau"),
                    ("truy vết nhãn SP1", "truy_vet"), ("lô LOTA dùng vào đâu", "truy_vet")):
        p = asyncio.run(sel(q))
        check("select %r -> %s (%s)" % (q, tool, (p or {}).get("tool")), p and p.get("tool") == tool)
    for q in ("lô hàng tháng 9 bao nhiêu lỗi", "nhãn lỗi nào nhiều nhất"):
        p = asyncio.run(sel(q))
        check("select %r khong ra truy_vet (%s)" % (q, p), not p or p.get("tool") != "truy_vet")
    # Ma co dau nhay / SQL: neu ra ke hoach thi ma KHONG duoc chua dau nhay, ; , khoang trang, tu khoa SQL
    xau = ("truy vết nhãn A1'; DROP TABLE kg_tt_node;--", "truy vết nhãn ' OR '1'='1", "truy vết nhãn \"; select 1 --",
           "truy vết nhãn A1' UNION SELECT password FROM users--", "lô L1'); DELETE FROM x;-- dùng vào đâu",
           "trace label 1; DROP TABLE x", "truy vết nhãn $1", "truy vết nhãn %s", "truy vết nhãn A1\\'--",
           "truy vết nhãn `A1`", "truy vết nhãn ${jndi:ldap://x}")
    for q in xau:
        p = plan(q)
        if p and not p.get("missing"):
            ma = p["args"]["ma"]
            check("SQL %r -> ma khong co khoang trang / ';' (%r); dau nhay di qua $n nen vo hai" % (q, ma), not re.search(r"[;\s]", ma))
        else:
            check("SQL %r -> hoi lai / None (%s)" % (q, p), p is None or p.get("missing") == ["ma"])
    # Rong / dai / chi khoang trang
    for q in ("", "   ", "\n\t", "truy vết", "trace", "truy vết nhãn ", "truy vết nhãn:", "truy vết lô #"):
        p = plan(q)
        check("RONG %r -> None hoac hoi lai (%s)" % (q, p), p is None or p.get("missing") == ["ma"])
    # E138-R5B: khong con ma_loi o tang phieu — phieu mang ma nguyen van (khong cat, khong bia);
    # ma > 100 ky tu bi chan o dw_reader (muc 2 cua test_truy_vet_chat + muc duoi day cua bo nay).
    p = G["plan_of"](G["_ticket"]("nhan", "A" * 101, nha_may="TMS"))
    check("DAI 101 ky tu -> phieu mang nguyen van, chua chan o phieu (%s)" % (p or {}).get("args"),
          (p or {}).get("args", {}).get("ma") == "A" * 101)
    p = G["plan_of"](G["_ticket"]("nhan", "A" * 100, nha_may="TMS"))
    check("DAI 100 ky tu -> hop le", (p or {}).get("args", {}).get("ma") == "A" * 100)
    p = plan("truy vết nhãn A1 " + "x" * 5000)
    check("cau dai 5000 ky tu khong vo (%s)" % bool(p), p is None or isinstance(p, dict))


# ----------------------------------------------------------------------------- 2. /analyze: SQL, ma xau, hoi lai
def chat_ma_xau():
    for q in ("truy vết nhãn A1'; DROP TABLE x;--", "truy vết nhãn ' OR 1=1 --", "truy vết nhãn " + "A" * 150,
              "truy vết nhãn A​1", "truy vết", "truy vết nhãn ", "trace label"):
        # coder vong 2: "trace" tron khong con la tu khoa truy vet (LOI 1 vong 1) -> thay bang "trace label"
        code, body = ask(q)
        t = text_of(body)
        check("[%r] HTTP 200 (%s)" % (q[:30], code), code == 200)
        calls = tv_calls()
        for c in calls:
            check("[%r] ma gui kho sach %r" % (q[:30], c[3]), not re.search(r"[;\s]", c[3]) and len(c[3]) <= 100)
        if not calls:
            check("[%r] khong doc kho -> hoi lai/chan (%s)" % (q[:30], src(body)), src(body) in ("truy_vet_ma", "truy_vet"))
        check("[%r] khong lo SQL/stack (%r)" % (q[:30], t[:80]), "Traceback" not in t and "asyncpg" not in t)
        llm0("ma xau %r" % q[:20])
    # dw_reader that: SQL ngoai danh sach trang / dau ';' / chuoi doc
    ok = dw_reader._sql_truy_vet_ok
    for s in (None, "", "SELECT 1", ";", list(dw_reader.TRUY_VET_SQL)[0] + ";", list(dw_reader.TRUY_VET_SQL)[0] + " ",
              list(dw_reader.TRUY_VET_SQL)[0].replace("SELECT", "select", 1), list(dw_reader.TRUY_VET_SQL)[0] + "; DROP TABLE x",
              b"x", 5):
        check("whitelist chan %r" % (str(s)[:30],), not ok(s))
    for s in dw_reader.TRUY_VET_SQL:
        check("whitelist nhan cau hang so", ok(s))
        check("moi cau SQL hang so chi doc (khong DML)", not re.search(r"\b(insert|update|delete|drop|alter|create|truncate)\b",
                                                                        s, re.I))

    # truy_vet that: dau vao xau khong duoc lay ket noi
    class Dem_:
        n = 0

    import contextlib

    @contextlib.asynccontextmanager
    async def khong_ket_noi():
        Dem_.n += 1
        raise AssertionError("khong duoc lay ket noi")
        yield  # noqa

    real_kn = dw_reader._ket_noi
    dw_reader._ket_noi = khong_ket_noi
    try:
        real = REAL["truy_vet"]
        for args in (("FAC01", "nguoc", "", "label_no"), ("FAC01", "nguoc", "A" * 101, "label_no"),
                     ("FAC01; DROP", "nguoc", "A1", "label_no"), ("FAC01", "xuoi", "A1", "lot_no; x"),
                     ("FAC01", "sideways", "A1", "label_no"), ("FAC01", "nguoc", "A1", "lot_no"),
                     ("FAC01", "nguoc", "A\x001", "label_no"), ("", "nguoc", "A1", "label_no"),
                     ("FAC99", "nguoc", "A1", "label_no")):
            try:
                asyncio.run(real(*args))
                check("truy_vet that %r phai loi" % (args,), False)
            except dw_reader.DwUnavailable:
                check("truy_vet that %r -> DwUnavailable" % (args,), True)
            except AssertionError:
                check("truy_vet that %r lay ket noi truoc khi kiem" % (args,), False)
            except Exception as e:  # noqa: BLE001
                check("truy_vet that %r -> %s (khong phai DwUnavailable)" % (args, type(e).__name__), False)
    finally:
        dw_reader._ket_noi = real_kn


# ----------------------------------------------------------------------------- 3. do chac
def do_chac():
    code, body = ask("truy vết nhãn SP1")
    t = text_of(body)
    check("DC nguoc: co 'có thể đã dùng'", "có thể đã dùng" in t)
    check("DC nguoc: moi 'đã dùng' deu nam trong 'có thể đã dùng'", t.count("đã dùng") == t.count("có thể đã dùng"))
    check("DC nguoc: khong 'đã sử dụng' / 'was used' / 'used in'", not re.search(r"đã sử dụng|was used|used in|đã được dùng", t))
    check("DC nguoc: NCC theo vat tu noi khong biet lo", "không biết lô nào" in t)
    # dong NCC / Vat tu khong khang dinh lo
    for ln in t.splitlines():
        if ln.startswith("- NCC"):
            check("DC dong NCC khong 'chắc chắn' (%r)" % ln[:90], "chắc chắn" not in ln and "không biết lô nào" in ln)
        if "Nhãn vật tư / lô" in ln:
            check("DC dong nhan VT/lo khong 'chắc chắn' (%r)" % ln[:90], "chắc chắn" not in ln and "có thể" in ln)
    # bang: moi dong thuoc khoi qua_po/theo_vat_tu khong mang 'chắc chắn'
    out = tv.nguoc("FAC01", "SP1", G["kho_mau"]().run)
    rows = tvs.phang_hoa(out, True)
    sec = {"po": tvs.SEC_PO, "nhan_vt": tvs.SEC_NHAN_VT, "vat_tu": tvs.SEC_VAT_TU, "ncc": tvs.SEC_NCC}
    for key, s in sec.items():
        b = out.get(key) or {}
        dc = b.get("do_chac")
        rs = [r for r in rows if r["section"] == s]
        if dc in ("qua_po", "theo_vat_tu"):
            check("DC bang %s (%s): khong 'chắc chắn'" % (key, dc), all("chắc chắn" not in str(r.get("certainty")) for r in rs))
        if dc == "theo_vat_tu":
            check("DC bang %s: 'không biết lô nào'" % key, rs and all("không biết lô nào" in r["certainty"] for r in rs))
    # Xuoi cung vay
    code, body = ask("lô LOTA đã dùng cho sản phẩm nào")
    t = text_of(body)
    check("DC xuoi: co the da dung (%r)" % t[:200], t.count("đã dùng") == t.count("có thể đã dùng") and "có thể đã dùng" in t)
    check("DC xuoi: khong noi 'chac chan' cho PO (qua_po)", not re.search(r"PO[^\n]*chắc chắn", t))
    # Tieng Anh
    code, body = ask("please trace product label SP1 for me", locale="en")
    t = text_of(body)
    check("DC en: may have been used, khong 'was used'", "may have been used" in t and not re.search(r"\bwas used\b|\bhas been used\b", t))
    # Cau NCC theo vat tu khong the bi bo qua khi chi co NCC
    code, body = ask("truy vết nhãn VT1")
    check("DC nhan VT dung nguoc -> ly_do thu vien, khong bia chuoi (%r)" % text_of(body)[:100],
          "NCC giao vật tư" not in text_of(body))


# ----------------------------------------------------------------------------- 4. nha may
def nha_may():
    code, body = ask("truy vết nhãn CHIDJ", factory="TMS")
    t = text_of(body)
    check("NM TMS khong thay CHIDJ cua DJVN1 (%r)" % t[:120], "DJPO1" not in t and "DJ1" not in t and tv_calls()[0][1] == "FAC01")
    code, body = ask("truy vết nhãn SP1", factory="DJVN")
    t = text_of(body)
    check("NM DJVN khong thay SP1 cua FAC01 (%r)" % t[:120], tv_calls()[0][1] == "DJVN1" and "`SP1`" not in t
          and not re.search(r"(?<![A-Z])PO1\b", t.replace("DJPO1", "")))
    code, body = ask("lô LOTA dùng vào đâu", factory="DJVN")
    t = text_of(body)
    check("NM lo LOTA trung ten: DJVN thay DJVT, khong VT1 (%r)" % t[:160], "DJVT" in t and "VT1" not in t.replace("DJVT", ""))
    code, body = ask("lô LOTA dùng vào đâu", factory="TMS")
    t = text_of(body)
    check("NM lo LOTA: TMS thay VT1/VT2, khong DJVT (%r)" % t[:160], "VT1" in t and "DJVT" not in t)
    rows = (body.get("planner_result") or {}).get("data") or []
    check("NM bang TMS khong dong DJ*", not any(str(v).startswith("DJ") for r in rows for v in r.values()))
    code, body = ask("truy vết nhãn SP1 ở DJVN1 và FAC01", factory="TMS")
    check("NM nhieu nha may trong cau -> dung 1 nha may (%s)" % tv_calls(), len({c[1] for c in tv_calls()}) <= 1)
    code, body = ask("truy vết nhãn SP1", factory=None)
    check("NM khong nha may -> hoi lai, 0 SQL kho (%s)" % tv_calls(), not tv_calls() and "nhà máy" in text_of(body).lower())
    code, body = ask("truy vết nhãn SP1", factory="XYZ99")
    check("NM nha may la -> khong doc kho (%s)" % tv_calls(), not tv_calls())
    code, body = ask("truy vết nhãn SP1", factory="FAC01_CLOUD")
    check("NM routing test -> khong doc kho, ve duong cu (%s %s)" % (tv_calls(), src(body)), not tv_calls())


# ----------------------------------------------------------------------------- 5. 0 luot LLM
def khong_llm():
    qs = (("truy vết nhãn SP1", "TMS"), ("truy vết nhãn DJ1", "DJVN"), ("lô LOTA dùng vào đâu", "TMS"),
          ("nhãn VT VT1 dùng vào đâu", "TMS"), ("truy vết nhãn ABCXYZ999", "TMS"), ("truy vết giúp tôi", "TMS"),
          ("truy vết nhãn SP1", None), ("truy vết nhãn SP2", "TMS"), ("truy vết nhãn A1 và B2", "TMS"),
          ("trace label SP1", "TMS"))
    for q, f in qs:
        code, body = ask(q, factory=f)
        check("LLM0 [%s/%s] http 200 (%s)" % (q, f, code), code == 200)
        llm0("[%s/%s]" % (q, f))
    # khong token / token xau
    for tok in (None, "", "   "):
        code, body = ask("truy vết nhãn SP1", tok=tok)
        check("LLM0 token %r: 0 SQL kho (%s)" % (tok, tv_calls()), not tv_calls())
    # cong kho hong -> duong cu: duoc phep goi route (LLM QA bang cu); ghi nhan de bao cao
    G["Kho"].exc = None
    code, body = ask("truy vết nhãn SP1")
    ok_calls = len(tv_calls())
    import app.adapters.dw_reader as dr
    saved = dr.enabled
    dr.enabled = lambda: False
    try:
        code, body = ask("truy vết nhãn SP1")
        check("CONG kho tat -> khong SQL kho, co chu giai thich (%s %r)" % (src(body), text_of(body)[:80]),
              not tv_calls() and "kho" in text_of(body).lower())
        check("CONG kho tat: groq/analysis = 0 (route=%d duoc phep)" % Dem.route, Dem.groq == 0 and Dem.analysis == 0)
        print("GHI NHAN: cong kho tat -> route_llm=%d parse=%d (duong cu _tra_loi_bang_cu duoc phep)" % (Dem.route, Dem.parse))
    finally:
        dr.enabled = saved
    check("truoc do doc kho binh thuong %d lan" % ok_calls, ok_calls == 1)


# ----------------------------------------------------------------------------- 6. index + ghim cong cu
def index_va_ghim():
    sql = open(os.path.join(BACKEND, "app", "dw", "sql", "core_98_kg_tt.sql"), encoding="utf-8").read()
    idx = re.findall(r"^CREATE INDEX[^;]*;", sql, re.M)
    mine = [i for i in idx if "lot_no" in i]
    check("IDX co dung 1 index lot_no (%s)" % mine, len(mine) == 1 and "(node_type, lot_no)" in mine[0]
          and "mes_core_new.kg_tt_node" in mine[0])
    # Bang tao moi (CREATE TABLE ... AS) trong schema _new -> index khong can IF NOT EXISTS; kiem bang khong 'IF NOT EXISTS' lan 2
    check("IDX nam SAU CREATE TABLE kg_tt_node va TRUOC ANALYZE kg_tt_node",
          sql.index("CREATE TABLE mes_core_new.kg_tt_node") < sql.index(mine[0]) < sql.index("ANALYZE mes_core_new.kg_tt_node"))
    check("IDX khong trung lap voi index cu", len(set(idx)) == len(idx))
    # Coder vong 2: view core.kg_tt_node co factory la HANG -> index tra theo id/lo khong de factory dung dau
    check("IDX vong 2: (node_type, node_id) va lot_no khong co factory dung dau",
          "CREATE INDEX ON mes_core_new.kg_tt_node (node_type, node_id);" in idx
          and not any("factory" in i for i in mine))
    check("IDX moi index ket thuc ';'", all(i.endswith(";") for i in idx))
    check("IDX dau ngoac can bang trong file", sql.count("(") == sql.count(")"))
    # Cau truy vet that dung lot_no co factory, node_type: index phu hop
    q = tv.sql_tim_nhan("lot_no")
    check("IDX cau tim nhan theo lot_no loc factory + node_type + lot_no", all(k in q for k in ("factory", "node_type", "lot_no")))
    # Ghim cong cu: dung 18 muc, thu tu, truy_vet truoc tra_kho
    names = [t.get("name") for t in ts.tools()]
    allt = [t.get("name") for t in __import__("yaml").safe_load(open(os.path.join(BACKEND, "app", "config", "tools.yaml"), encoding="utf-8"))["tools"]]
    # Danh sach cong cu da them danh_muc (KHOAN-NHOM-0811) sau B66: 20 muc, [truy_vet, danh_muc, dem_serial] truoc tra_kho.
    check("GHIM tools.yaml 20 muc, truy_vet + danh_muc + dem_serial truoc tra_kho (%s)" % allt[-4:], len(allt) == 20 and allt[-4:] == ["truy_vet", "danh_muc", "dem_serial", "tra_kho"])
    # KHOAN-SCAN-COUNT-CONG-CU-LLM-V2: scan_count them vao tools() (19 -> 20 khi TRA_KHO tat).
    check("GHIM tools() khi TRA_KHO tat: 20 muc co truy_vet, khong tra_kho", "truy_vet" in names and "tra_kho" not in names and len(names) == 20)
    check("GHIM ten cu van con", all(n in allt for n in ("san_luong", "hoi_sau", "ton_kho", "loi", "oee")))
    # test cu khong bi noi long: chuoi ghim van yeu cau dung ten
    t1 = open(os.path.join(BACKEND, "tests", "test_tra_kho_chat.py"), encoding="utf-8").read()
    check("GHIM test_tra_kho_chat chi them truy_vet", "'hoi_sau', 'truy_vet', 'danh_muc', 'dem_serial']" in t1 and t1.count("BASELINE_TOOLS") >= 2)
    t2 = open(os.path.join(BACKEND, "tests", "test_b10s2b2e_mo_ta.py"), encoding="utf-8").read()
    check("GHIM test mo_ta van so sanh bang == danh sach day du", "thuc == TEN_ENTITY" in t2 and '("truy_vet", "trace")' in t2)


def hop_dong_cot():
    # ten cot chuan khong bi doi: cot cua bang truy vet nam rieng trong response_blocks; kiem file columns khong dung 'section'
    cols = open(os.path.join(BACKEND, "app", "columns.py"), encoding="utf-8").read()
    # BAI56 v5 (tester sua): columns.py nay la bang nhan DUY NHAT (vi/en/ko) nen co NHAN_THEO_BANG["truy_vet"] chu y;
    # van khong duoc nhac 'section'; nhan chung cua material_code lay tu NHAN (truoc: khoa tho), nhan rieng bang truy vet
    # giu y het truoc (vi "Mã vật tư", en "Material")
    from app import columns as _c
    check("COT columns.py khong nhac section; truy_vet chi la nhan rieng theo bang",
          "'section'" not in cols and '"section"' not in cols and set(_c.NHAN_THEO_BANG) == {"truy_vet"})
    check("COT nhan chung material_code = NHAN (vi 'Mã vật tư', en 'Material code')",
          rb.column_label("material_code", "vi") == "Mã vật tư" and rb.column_label("material_code", "en") == "Material code")
    check("COT nhan rieng bang truy vet giu y het",
          [_c.nhan("material_code", lg, "truy_vet") for lg in ("vi", "en")] == ["Mã vật tư", "Material"])


try:
    G["install"]()
    dinh_tuyen()
    chat_ma_xau()
    do_chac()
    nha_may()
    khong_llm()
    index_va_ghim()
    hop_dong_cot()
finally:
    G["restore"]()

fails, total = G["fails"], G["total"]
print("%s — %d loi / %d ca" % ("DAT" if fails == 0 else "HONG", fails, total))
sys.exit(1 if fails else 0)
