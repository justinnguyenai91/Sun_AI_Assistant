# -*- coding: utf-8 -*-
"""Kiem thu lop D (B11c): cases_d.yaml, bo dung dung_lop_d.py va CSV docs/eval-lop-d/lop-d-B11c.csv.

Chay:  python tests/test_b11c_lop_d.py      (tu thu muc Backend). Thuan Python: khong Docker, khong Groq, khong MES —
SQL thay bang ham gia, so cua CSV that dung lai tu chinh CSV.

Phan cuoi chay DOT BIEN: sua ma dung_lop_d.py trong bo nho (bo chan select *, bo kiem trung cau, ...) roi chay lai
bo kiem — moi dot bien phai lam it nhat mot ca do; dot bien song sot = bo kiem khong bat duoc loi do.
"""
import contextlib
import copy
import io
import os
import re
import shutil
import sys
import tempfile
import types
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
EVAL = os.path.join(HERE, "eval")
sys.path.insert(0, EVAL)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import dung_lop_d as goc  # noqa: E402

SRC_PATH = os.path.join(EVAL, "dung_lop_d.py")


def _sql_hop_le():
    return ("SELECT sum(s.qty) AS san_luong, count(*) AS bc_dong FROM core.fact_production_scan s "
            "WHERE s.factory = 'FAC01' AND s.date BETWEEN DATE '2026-08-01' AND DATE '2026-08-31' ORDER BY 1")


def _runner_tu_csv(m, rows_csv):
    """SQL gia: tra lai dung ket qua da ghi trong CSV (dung nguoc dap_an_so + bang_chung) va nguon_kho."""
    by_sql = {}
    for r in rows_csv:
        if r["loai"] in m.CO_SQL:
            header, rows = m.tach(r["dap_an_so"], r["bang_chung"])
            nguon = dict(kv.split("=", 1) for kv in r["nguon_kho"].split("; "))
            by_sql[r["sql"]] = (header, rows, nguon)

    def run(sql):
        return by_sql[sql.strip()]
    return run


def kiem_tat_ca(m):
    """Moi ca la (ten, dat?). Nhan module de chay lai tren ban dot bien."""
    ca = []

    def check(ten, cond):
        ca.append((ten, bool(cond)))

    # ---------------- 1. CSV that: BOM, cot, 30 dong, khop YAML
    raw = open(m.CSV_PATH, "rb").read()
    check("csv co BOM utf-8", raw.startswith(b"\xef\xbb\xbf"))
    # repo dat core.autocrlf=input: CRLF trong file se bi doi khi commit -> ban checkout lech byte
    check("csv khong co CR (git khong doi byte)", b"\r" not in raw)
    check("csv khong byte dieu khien la", not any(b in raw for b in (bytes([8]), bytes([0]), bytes([27]))))
    rows = m.doc_csv(m.CSV_PATH)
    check("csv dung 30 dong (%d)" % len(rows), len(rows) == 30)
    check("cot dung thu tu, cot cuoi chu_sp_danh_dau", m.COLUMNS[-1] == "chu_sp_danh_dau" and m.COLUMNS == [
        "id", "vai_tro", "ma_goc", "nha_may", "cau_hoi", "ky", "loai", "dap_an_so", "sql", "bang_chung",
        "nguon_kho", "ghi_chu", "chu_sp_danh_dau"])
    check("chu_sp_danh_dau con trong", all(r["chu_sp_danh_dau"] == "" for r in rows))
    cases = m.doc_cases(m.CASES)
    check("yaml dat luat (%s)" % m.kiem_bo(cases)[:3], m.kiem_bo(cases) == [])
    check("yaml = csv cung thu tu id", [str(c["id"]) for c in cases] == [r["id"] for r in rows])
    ids = [r["id"] for r in rows]
    check("id csv duy nhat", len(set(ids)) == len(ids))
    cau = [m.chuan_cau(r["cau_hoi"]) for r in rows]
    check("cau hoi csv duy nhat (chuan hoa)", len(set(cau)) == len(cau))
    check("du 7 vai tro", {r["vai_tro"] for r in rows} == set(m.VAI_TRO) and len(m.VAI_TRO) == 7)
    for la in m.LOAI:
        check("loai %s >= 2" % la, sum(1 for r in rows if r["loai"] == la) >= 2)
    for r in rows:
        if r["loai"] == "hoi_lai":
            check("%s hoi_lai: ky rong, sql rong, dap an hoi lai" % r["id"],
                  r["ky"] == "" and r["sql"] == "" and r["dap_an_so"] == "hỏi lại" and r["bang_chung"]
                  and r["nguon_kho"] == "")
        elif r["loai"] == "chua_co_du_lieu":
            check("%s chua_co: sql rong, dap an chua co" % r["id"],
                  r["sql"] == "" and r["dap_an_so"] == "chưa có dữ liệu" and r["bang_chung"])
        else:
            check("%s so/vi_sao: ky dong, dap an + bang chung" % r["id"],
                  r["ky"] in m.KY_DONG and r["dap_an_so"] and r["bang_chung"] and "=" in r["dap_an_so"])
            check("%s sql dat luat" % r["id"], m.kiem_sql(r["sql"]) == [])
            check("%s nguon_kho dung schema nha may (%s)" % (r["id"], r["nguon_kho"]), re.fullmatch(
                "; ".join(r"%s=raw_%s_\d{8}" % (s, s.split("_")[1]) for s in m.NHA_MAY[r["nha_may"]]),
                r["nguon_kho"]) is not None)
            check("%s dap an khong o rong (ghi NULL ro)" % r["id"],
                  not re.search(r"=(;| \||$)", r["dap_an_so"]))

    # ---------------- 2. Dung lai YAML -> CSV voi SQL gia ra DUNG tung byte file da ghi
    run = _runner_tu_csv(m, rows)
    moi, loi = m.dung_bo(cases, run)
    check("dung lai khong loi (%s)" % loi[:2], loi == [])
    check("dung lai = tung byte CSV da ghi", m.ghi_csv(moi) == raw)
    check("dung hai lan cung byte", m.ghi_csv(m.dung_bo(cases, run)[0]) == m.ghi_csv(moi))

    # ---------------- 3. Luat SQL: bat dung, khong bat nham
    ok = _sql_hop_le()
    check("sql mau dat", m.kiem_sql(ok) == [])
    sai = {
        "select *": ok.replace("sum(s.qty) AS san_luong", "*"),
        "select distinct *": ok.replace("SELECT sum(s.qty) AS san_luong,", "SELECT DISTINCT *, 1 AS a,"),
        "bi danh .*": ok.replace("sum(s.qty) AS san_luong", "s.*"),
        "; giua": ok + "; SELECT 1 AS bc_x FROM core.dim_period ORDER BY 1",
        "; cuoi": ok + ";",
        "delete": "WITH d AS (DELETE FROM core.fact_defect RETURNING 1) " + ok,
        "update": ok.replace("WHERE", "WHERE (SELECT 1 FROM (UPDATE x SET y = 1) z) AND"),
        "set": "SET statement_timeout = 0",
        "pg_sleep": ok.replace("count(*)", "pg_sleep(100)"),
        "password": ok.replace("sum(s.qty)", "max(u.password)"),
        "i_name": ok.replace("sum(s.qty)", "max(e.i_name)"),
        "gia": ok.replace("sum(s.qty)", "max(p.unit_price)"),
        "ty gia": ok.replace("sum(s.qty)", "max(m.exchangerate)"),
        "reason_text tu do": ok.replace("sum(s.qty)", "max(s.reason_text)"),
        # Giu core.fact_ that trong cau: luat nguon cam phai tu bat, khong nho luat "phai doc core.fact_*"
        "facts_daily": ok.replace("WHERE", "JOIN core.facts_daily_output o ON o.line_code = s.line_code WHERE"),
        "kg_edge": ok.replace("WHERE", "JOIN core.kg_edge g ON g.src_id = s.scan_id WHERE"),
        "schema ban sao": ok.replace("WHERE", "JOIN core_tms.fact_defect d ON d.po_id = s.po_id WHERE"),
        "mes_raw": ok.replace("WHERE", "JOIN mes_raw.t_label t ON t.id = s.scan_id WHERE"),
        "khong order by": ok.replace(" ORDER BY 1", ""),
        "khong cot bc_": ok.replace("AS bc_dong", "AS dong"),
        "dau gach nguoc psql": ok.replace("ORDER BY 1", "ORDER BY 1 " + chr(92) + "! id"),
        "insert ... into": "SELECT 1 AS a, 2 AS bc_b INTO t FROM core.dim_period ORDER BY 1",
        "rong": "   ",
        "khong bat dau select": "VALUES (1) " + ok,
    }
    for ten, s in sai.items():
        check("sql cam: %s" % ten, m.kiem_sql(s) != [])
    khong_nham = {
        "chuoi 'DELETED'": ok.replace("s.factory = 'FAC01'", "s.state <> 'DELETED' AND s.factory = 'FAC01'"),
        "cot updated_at": ok.replace("count(*) AS bc_dong", "max(s.updated_at) AS bc_dong"),
        "chu thich co tu delete": "-- khong delete gi\n" + ok,
        "chuoi co dau ;": ok.replace("'FAC01'", "'FAC;01'"),
        "co_so (khong phai do)": ok.replace("AS san_luong", "AS co_so"),
    }
    for ten, s in khong_nham.items():
        check("sql khong bat nham: %s (%s)" % (ten, m.kiem_sql(s)), m.kiem_sql(s) == [])
    import time
    t0 = time.monotonic()
    for s in ("SELECT '" + "''" * 3000 + "x", "/*" * 3000, "select " + "a" * 5000 + "'" * 2001, "--" * 3000):
        m.kiem_sql(s)
    check("regex luat SQL khong treo voi chuoi dai (ReDoS)", time.monotonic() - t0 < 2)
    check("chuoi chua dong khong lam lot tu khoa", m.kiem_sql(ok + " AND 'x' = 'y' ; DROP TABLE a") != [])

    # ---------------- 4. Luat bo: trung id / trung cau / thieu vai tro / it loai / sai so cau
    def loi_khi(sua):
        cs = copy.deepcopy(cases)
        sua(cs)
        return m.kiem_bo(cs)
    check("trung id bi bat", any("trung id" in e for e in loi_khi(lambda cs: cs[1].update(id=cs[0]["id"]))))

    def _trung_cau(cs):
        # Cung cau, khac hoa/thuong, khoang trang, dang NFD -> van la trung
        cs[1]["cau_hoi"] = "  " + unicodedata.normalize("NFD", cs[0]["cau_hoi"].upper()).replace(" ", "   ") + " "
    check("trung cau (hoa/thuong, khoang trang, NFD) bi bat", any("trung cau" in e for e in loi_khi(_trung_cau)))

    def _trung_cau_vo_hinh(cs):
        # ZWSP, BOM giua cau, NBSP thay dau cach: mat nguoi khong phan biet -> van la trung
        q = cs[0]["cau_hoi"]
        cs[1]["cau_hoi"] = chr(0xFEFF) + q[:3] + chr(0x200B) + q[3:].replace(" ", chr(0xA0), 1)
    check("trung cau (ky tu vo hinh, NBSP) bi bat", any("trung cau" in e for e in loi_khi(_trung_cau_vo_hinh)))
    check("chuan_cau rong / None", m.chuan_cau(None) == "" and m.chuan_cau(chr(0x200B) + "  ") == "")
    check("thieu vai tro bi bat", any("thieu vai tro" in e for e in loi_khi(
        lambda cs: [c.update(vai_tro="to_truong") for c in cs if c["vai_tro"] == "thu_kho"])))
    def _con_mot_hoi_lai(cs):
        for c in [x for x in cs if x["loai"] == "hoi_lai"][1:]:
            c["loai"] = "chua_co_du_lieu"
    check("loai < 2 bi bat", any("loai hoi_lai chi co 1" in e for e in loi_khi(_con_mot_hoi_lai)))
    check("29 cau bi bat", any("can dung 30" in e for e in loi_khi(lambda cs: cs.pop())))
    i_hl = next(i for i, c in enumerate(cases) if c["loai"] == "hoi_lai")
    i_so = next(i for i, c in enumerate(cases) if c["loai"] == "so")
    check("hoi_lai co ky bi bat", loi_khi(lambda cs: cs[i_hl].update(ky="2026-08")) != [])
    check("hoi_lai co sql bi bat", loi_khi(lambda cs: cs[i_hl].update(sql=ok)) != [])
    check("hoi_lai thieu bang_chung bi bat", loi_khi(lambda cs: cs[i_hl].update(bang_chung="")) != [])
    check("so ky thang mo bi bat", loi_khi(lambda cs: cs[i_so].update(ky="2026-10")) != [])
    check("so ky rong bi bat", loi_khi(lambda cs: cs[i_so].update(ky=None)) != [])
    check("so thieu cach_doc bi bat", loi_khi(lambda cs: cs[i_so].update(cach_doc="")) != [])
    check("so ghi bang_chung tay bi bat", loi_khi(lambda cs: cs[i_so].update(bang_chung="tu viet")) != [])
    check("vai tro la bi bat", loi_khi(lambda cs: cs[i_so].update(vai_tro="ceo")) != [])
    check("nha may la bi bat", loi_khi(lambda cs: cs[i_so].update(nha_may="FAC02")) != [])

    # ---------------- 5. Dinh dang so: 0 va NULL khac nhau, thap phan on dinh
    dd = m.dinh_dang
    check("NULL ghi ro", dd(None) == "NULL" and dd("") == "NULL")
    check("NaN / Infinity giu nguyen chu, khong thanh 0", dd("NaN") == "NaN" and dd("Infinity") == "Infinity"
          and dd("-Infinity") == "-Infinity")
    check("so rat lon giu nguyen", dd("1" + "0" * 400) == "1" + "0" * 400
          and dd("1" + "0" * 30 + ".500") == "1" + "0" * 30 + ".5")
    check("0 giu la 0", dd("0") == "0" and dd("0.000") == "0" and dd("-0") == "0")
    check("bo 0 thua", dd("2970.0000000000000000") == "2970" and dd("12.50") == "12.5" and dd("-3.10") == "-3.1")
    check("so nguyen / chu giu nguyen", dd("100") == "100" and dd("1e+06") == "1e+06" and dd("D001001") == "D001001")
    check("ma co dau cham khong bi cat", dd("10.20.30") == "10.20.30" and dd("v1.0x") == "v1.0x")
    check("dinh dang luy dang", all(dd(dd(x)) == dd(x) for x in ("12.50", "0.000", "", "-0", "abc")))

    # ---------------- 6. Ket qua psql: dau phay / xuong dong / nhay, ban kho doi giua chung, dang hong
    N = "nguon_tms,nguon_djvn\nraw_tms_20261005,raw_djvn_20261005\n"
    out = N + 'ten,qty,bc_n\n"a,b' + "\n" + 'c ""q""",12.50,\n' + N
    h, rs, ng = m.doc_ket_qua(out)
    check("psql csv: phay/xuong dong/nhay giu nguyen", h == ["ten", "qty", "bc_n"] and rs == [['a,b\nc "q"', "12.50", ""]]
          and ng == {"core_tms": "raw_tms_20261005", "core_djvn": "raw_djvn_20261005"})
    check("ghep: NULL ro, so gon", m.ghep(h, rs, False) == 'ten=a,b\nc "q"; qty=12.5' and m.ghep(h, rs, True) == "bc_n=NULL")
    doi = N + "a,bc_b\n1,2\n" + "nguon_tms,nguon_djvn\nraw_tms_20261006,raw_djvn_20261005\n"
    try:
        m.doc_ket_qua(doi)
        check("kho doi giua luc chay -> loi", False)
    except m.LoiSQL:
        check("kho doi giua luc chay -> loi", True)
    for ten, bad in (("rong", ""), ("thieu nguon sau", N + "a,bc_b\n1,2\n"),
                     ("lech so cot", N + "a,bc_b\n1,2,3\n" + N)):
        try:
            m.doc_ket_qua(bad)
            check("psql hong (%s) -> loi" % ten, False)
        except m.LoiSQL:
            check("psql hong (%s) -> loi" % ten, True)
    h0, r0, _ = m.doc_ket_qua(N + "a,bc_b\n" + N)
    check("0 dong doc duoc (de dung_dong bao loi)", h0 == ["a", "bc_b"] and r0 == [])
    k = m.boc_lenh(ok + " ;  ", 45)
    check("boc lenh: chi doc, timeout, nguon truoc+sau, bo ; cuoi",
          "READ ONLY" in k and "statement_timeout = '45s'" in k and k.count("obj_description('core_tms'") == 2
          and (ok + "\n;") in k and "COMMIT" in k)

    # ---------------- 7. dung_dong: 0 dong / loi SQL / thieu bc_ -> loi, khong ghi o rong
    c_so = copy.deepcopy(cases[i_so])
    NG = {"core_tms": "raw_tms_20261005", "core_djvn": "raw_djvn_20261005"}
    for ten, kq in (("0 dong", (["a", "bc_b"], [], NG)), ("khong cot bc_", (["a"], [["1"]], NG)),
                    ("chi cot bc_", (["bc_a"], [["1"]], NG)),
                    ("nguon trong", (["a", "bc_b"], [["1", "2"]], {"core_tms": "", "core_djvn": ""}))):
        try:
            m.dung_dong(c_so, lambda s, kq=kq: kq)
            check("dung_dong %s -> loi" % ten, False)
        except m.LoiSQL:
            check("dung_dong %s -> loi" % ten, True)

    def hong(_sql):
        raise m.LoiSQL("canceling statement due to statement timeout")
    _, loi = m.dung_bo(cases, hong)
    check("SQL loi: moi cau co SQL deu bao", len(loi) == sum(1 for c in cases if c["loai"] in m.CO_SQL))
    t = tempfile.mkdtemp(prefix="b11c_")
    try:
        p = os.path.join(t, "x.csv")
        cu_chay = m.chay_psql
        m.chay_psql = lambda sql, timeout_s=60: hong(sql)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                rc = m.main(["--csv", p])
        finally:
            m.chay_psql = cu_chay
        check("SQL loi -> ma 1, KHONG ghi CSV", rc == 1 and not os.path.exists(p) and not os.path.exists(p + ".tam"))

        # ---------------- 8. --kiem-lai: khop / lech so / ban kho khac
        shutil.copyfile(m.CSV_PATH, p)
        that = _runner_tu_csv(m, rows)

        def chay_main(runner):
            cu = m.chay_psql
            m.chay_psql = lambda sql, timeout_s=60: runner(sql)
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    return m.main(["--csv", p, "--kiem-lai"])
            finally:
                m.chay_psql = cu
        check("kiem-lai khop -> 0", chay_main(that) == 0)

        def doi_so(sql):
            h, rs, ng = that(sql)
            return h, [[(v + "1") if v and i == 0 else v for i, v in enumerate(r)] for r in rs], ng

        def doi_kho(sql):
            h, rs, ng = that(sql)
            return h, rs, {k: v[:-1] + "9" for k, v in ng.items()}

        def doi_ca_hai(sql):
            h, rs, _ = doi_so(sql)
            return h, rs, doi_kho(sql)[2]
        check("kiem-lai lech so cung ban kho -> 1", chay_main(doi_so) == 1)
        check("kiem-lai ban kho khac, so giu -> 0", chay_main(doi_kho) == 0)
        check("kiem-lai ban kho khac + so doi -> 2", chay_main(doi_ca_hai) == 2)
        check("kiem-lai SQL loi -> 1", chay_main(hong) == 1)
    finally:
        shutil.rmtree(t)

    ky = m.so_lai(rows, rows)
    check("so_lai giong -> KHOP het", all(tt == "KHOP" for _, tt, _ in ky) and len(ky) == 30)
    sua = copy.deepcopy(rows)
    sua[0]["cau_hoi"] += " ?"
    check("so_lai cau doi -> LECH_YAML", m.so_lai(rows, sua)[0][1] == "LECH_YAML")
    # Cau TMS: chi kho DJVN dung lai thi khong phai "ban kho khac"
    sua = copy.deepcopy(rows)
    for r in sua:
        if r["loai"] in m.CO_SQL:
            ng = {"core_tms": "raw_tms_20261005", "core_djvn": "raw_djvn_20261099"}
            r["nguon_kho"] = m.nguon_cua(r["nha_may"], ng)
    tms = [r["id"] for r in rows if r["nha_may"] == "TMS" and r["loai"] in m.CO_SQL]
    kq = dict((i, tt) for i, tt, _ in m.so_lai(rows, sua))
    check("kho DJVN doi khong lam cau TMS thanh ban kho khac", tms and all(kq[i] == "KHOP" for i in tms))
    check("kho DJVN doi -> cau DJVN / TMS+DJVN la KHOP_KHO_KHAC", all(
        kq[r["id"]] == "KHOP_KHO_KHAC" for r in rows if "DJVN" in r["nha_may"] and r["loai"] in m.CO_SQL))

    # ---------------- 9. ghi_csv: BOM + truong co phay / xuong dong / nhay doc lai dung
    d = {k: "" for k in m.COLUMNS}
    d.update(id="X", sql="SELECT 'a,b' AS x,\n  1 AS bc_y", ghi_chu='nhay "kep", phay')
    b = m.ghi_csv([d])
    t2 = tempfile.mkdtemp(prefix="b11c_")
    try:
        p2 = os.path.join(t2, "y.csv")
        open(p2, "wb").write(b)
        back = m.doc_csv(p2)
    finally:
        shutil.rmtree(t2)
    check("ghi_csv BOM + doc lai nguyen van", b.startswith(b"\xef\xbb\xbf") and back == [d])
    return ca


# ---------------------------------------------------------------- dot bien
DOT_BIEN = [
    ("bo chan select *", 'if re.search(r"select\\s+(distinct\\s+)?\\*|\\.\\*", tran):', "if False:"),
    ("bo kiem trung cau", 'for x in sorted({q for q in cau if cau.count(q) > 1}):', "for x in []:"),
    ("bo chuan hoa NFC khi so cau", 'unicodedata.normalize("NFC", str(s or ""))', 'str(s or "")'),
    ("bo bo ky tu vo hinh khi so cau", 'if unicodedata.category(ch) != "Cf"', ""),
    ("bo gop khoang trang khi so cau", 'return re.sub(r"\\s+", " ", s).strip().lower()', "return s.strip().lower()"),
    ("bo bo chuoi truoc khi do tu khoa", "tran = _bo_chuoi(s).lower()", "tran = s.lower()"),
    ("bo chan facts_daily / kg", '    for w in NGUON_CAM:\n        if w in tran:', '    for w in ():\n        if w in tran:'),
    ("bo bat buoc ORDER BY", 'if not re.search(r"\\border\\s+by\\b", tran):', "if False:"),
    ("nguon_kho ghi ca hai schema", 'for sch in NHA_MAY.get(nha_may, ()):', 'for sch in ("core_tms", "core_djvn"):'),
    ("0 dong ghi nhu dung", '    if not rows:\n            raise LoiSQL("%s: SQL ra 0 dong"', '    if False:\n            raise LoiSQL("%s: SQL ra 0 dong"'),
    ("NULL ghi thanh rong", 'return "NULL"', 'return ""'),
    ("bo kiem ban kho doi giua chung", "if truoc != sau:", "if False:"),
    ("ban kho khac tinh la lech so", 'kq.append((r["id"], "KHO_KHAC" if kho_khac else "LECH_SO", ct))',
     'kq.append((r["id"], "LECH_SO", ct))'),
    ("bo chan cot cam", 'loi.append("cot cam: %s" % w)', "pass"),
    ("ghi CSV khi SQL loi", '    if loi:\n        print("SQL LOI', '    if False:\n        print("SQL LOI'),
    ("bo chan dau gach nguoc", 'if "\\\\" in s:', "if False:"),
]


def nap_dot_bien(cu, moi):
    src = open(SRC_PATH, encoding="utf-8").read()
    if cu not in src:
        return None
    mod = types.ModuleType("dung_lop_d_dot_bien")
    mod.__file__ = SRC_PATH
    exec(compile(src.replace(cu, moi, 1), SRC_PATH, "exec"), mod.__dict__)
    return mod


def main():
    tong, sai = 0, 0
    for ten, ok in kiem_tat_ca(goc):
        tong += 1
        if not ok:
            sai += 1
            print("SAI  " + ten)
    for ten, cu, moi in DOT_BIEN:
        tong += 1
        mod = nap_dot_bien(cu, moi)
        if mod is None:
            sai += 1
            print("SAI  dot bien '%s': khong tim thay doan ma de sua (ma da doi?)" % ten)
            continue
        try:
            do = [t for t, ok in kiem_tat_ca(mod) if not ok]
        except Exception as e:  # dot bien lam vo han bo kiem cung la bi bat
            do = ["%s: %s" % (type(e).__name__, e)]
        if not do:
            sai += 1
            print("SAI  dot bien '%s' SONG SOT — bo kiem khong bat" % ten)
    print("%d/%d ca dung" % (tong - sai, tong))
    print("DAT — 0 loi" if not sai else "HONG — %d loi" % sai)
    return 1 if sai else 0


if __name__ == "__main__":
    sys.exit(main())
