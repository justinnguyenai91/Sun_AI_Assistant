# -*- coding: utf-8 -*-
"""Tester doc lap B11c (eval lop D) — vong 1.

Chay:  python tests/test_b11c_tester.py   (tu thu muc Backend). Thuan Python: khong Docker, khong Groq, khong MES.

1. NEO SO: dap an cua 15 cau da duoc tester tu tinh lai bang SQL rieng (khong chep SQL coder) tren ban kho
   raw_tms_20261005 / raw_djvn_20261005. CSV dung lai tu ban kho khac -> bo qua phan neo (in BO QUA), khong do.
2. Luat noi dung CSV ma bo kiem cua coder khong kiem: loc dung nha may trong SQL, dung tach scope/is_valid,
   loi tach level, cau so/vi_sao co moc thoi gian, cau hoi_lai khong co moc, de khong lo so dap an,
   ma_goc khop vai tro, nguon_kho dung schema.
3. Ca co tinh lam hong bo kiem / dinh dang (Anh/Han, thang mo 12/2026, 01/2027, nha may la, so am, bang trong).
4. Dot bien: (a) du lieu CSV doi trong bo nho, (b) chep dung_lop_d.py vao mkdtemp, sua, nap lai.
5. GHI NHAN (NEN SUA SAU): lo hong da biet cua bo kiem — in ra, KHONG tinh la loi.
"""
import importlib.util
import io
import os
import re
import shutil
import sys
import tempfile
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
EVAL = os.path.join(HERE, "eval")
sys.path.insert(0, EVAL)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import dung_lop_d as goc  # noqa: E402

SRC_PATH = os.path.join(EVAL, "dung_lop_d.py")

# Ban kho tester da doi chieu (06/10/2026)
NGUON_DA_DOI_CHIEU = {"core_tms": "raw_tms_20261005", "core_djvn": "raw_djvn_20261005"}

# id -> cac o 'cot=gia' phai co trong dap_an_so (tester tu tinh bang SQL rieng)
NEO = {
    "D03": ["may=TMS-024-0001", "so_lan=5", "phut=1119.5", "may=TMS-022-0001", "phut=894.1",
            "may=TMS-023-0001", "phut=874"],
    "D05": ["ke_hoach=1367", "thuc_te_lenh=1366", "san_luong_quet=1366", "loi_tp_manual=1", "con_no=1"],
    "D06": ["chuyen=BA00; so_lenh=2; ke_hoach=6800; thuc_te=6776; hoan_thanh_pct=99.65",
            "chuyen=CA01; so_lenh=22; ke_hoach=12354; thuc_te=10160; hoan_thanh_pct=82.24",
            "chuyen=MO01; so_lenh=18; ke_hoach=13064; thuc_te=10897; hoan_thanh_pct=83.41",
            "chuyen=RA01; so_lenh=20; ke_hoach=12552; thuc_te=11684; hoan_thanh_pct=93.08",
            "chuyen=SA01; so_lenh=15; ke_hoach=10636; thuc_te=10636; hoan_thanh_pct=100"],
    "D09": ["lo_kiem_nhap=1143", "lo_co_hang_loi=101", "so_ncc=29", "so_ncc_co_lo_loi=5", "so_luong_ng=860"],
    "D13": ["ma_loi=AF00003", "tong=1497", "loi_09_2025_02_2026=0", "loi_03_08_2026=1497",
            "san_luong_09_2025_02_2026=5184", "san_luong_03_08_2026=9498", "ma_loi=MA00001; hien_tuong=Tuôn ren; tong=109",
            "ma_loi=MH00013", "tong=78", "loi_09_2025_02_2026=35"],
    "D14": ["model=10109-MO0-Z; loi_t8=275; loi_nen=0; san_luong_model_t8=6624"],
    "D15": ["ky=nen_28_ngay; ca=D001001; loi_manual=292; san_luong=78082",
            "ky=nen_28_ngay; ca=D001002; loi_manual=5; san_luong=2842",
            "ky=thang_8; ca=D001001; loi_manual=371; san_luong=49325",
            "ky=thang_8; ca=D001002; loi_manual=7; san_luong=NULL",
            "ky=thang_8; ca=D001003; loi_manual=3; san_luong=NULL"],
    "D18": ["so_lan=5", "tong_phut=1119.5", "lan_dai_nhat_phut=508.8"],
    "D19": ["loai_dung=machine; so_lan=127; tong_phut=11901.1", "loai_dung=production; so_lan=157; tong_phut=2970"],
    "D22": ["so_vat_tu=1342", "vt_co_nhap=774", "vt_co_xuat_cho_chuyen=898", "vt_lech_ton=2",
            "vat_tu_lech=10532553GC,8069-RA0"],
    "D25": ["ky=2026-07; dau_ky=49641", "dc_giam=359", "ton_mes=49641", "lech=359",
            "ky=2026-08; dau_ky=49641; nhap=90000", "xuat_cho_chuyen=94641", "dc_giam=12492", "ton_tinh=32508",
            "ton_mes=45000", "lech=12492"],
    "D26": ["chuyen=BA00; ky=thang_8; phut_lich=450; phut_dung_line=0; oa_pct=100; san_luong=6575",
            "chuyen=CA01; ky=thang_8; phut_lich=8970; phut_dung_line=1295; oa_pct=85.56; san_luong=9172; loi_manual=14",
            "chuyen=MO01; ky=thang_8; phut_lich=9060; phut_dung_line=310; oa_pct=96.58; san_luong=10897; loi_manual=313",
            "chuyen=RA01; ky=thang_7; phut_lich=15750; phut_dung_line=1690",
            "chuyen=SA01; ky=thang_8; phut_lich=7950; phut_dung_line=30; oa_pct=99.62; san_luong=10636; loi_manual=23"],
    "D27": ["phut=690; pct=23.23", "so_lan=73; phut=625; pct=21.04", "so_lan=13; phut=580; pct=19.53"],
    "D28": ["nha_may=FAC01; san_luong=49325; so_chuyen_co_quet=5; loi_tp_manual=381; loi_tp_auto=1720; "
            "loi_linh_kien=2181.15; phut_dung_line=2970; phut_dung_may=11901.1",
            "nha_may=DJVN1; san_luong=3728257; so_chuyen_co_quet=16; loi_tp_manual=0; loi_tp_auto=0; "
            "loi_linh_kien=33083.29; phut_dung_line=0; phut_dung_may=1261.4"],
    "D29": ["ky=nen_28_ngay; san_luong=80924; ngay_co_quet=25", "phut_lich=55635; sl_moi_phut_lich=1.455; "
            "phut_dung_line=3357; oa_pct=93.97; phut_dung_may=9923.8",
            "ky=thang_8; san_luong=49325; ngay_co_quet=21", "phut_lich=38055", "oa_pct=92.2", "phut_dung_may=11901.1"],
}

TIEN_TO_VAI = {"SX": "to_truong", "KH": "ke_hoach", "MH": "mua_hang", "QA": "qc_qa", "BT": "bao_tri",
               "KO": "thu_kho", "GD": "giam_doc"}
MA_NM = {"TMS": ("FAC01",), "DJVN": ("DJVN1",), "TMS+DJVN": ("FAC01", "DJVN1")}

# Moc thoi gian trong cau hoi (vi): thang/nam, ngay dd/mm, 'thang 8', 'hom nay', 'tuan', 'nam nay' ...
MOC = re.compile(r"\d{1,2}/\d{4}|\d{1,2}/\d{1,2}|\b20\d\d\b|tháng\s*\d|hôm (nay|qua)|tuần|năm nay|quý|"
                 r"\b(today|yesterday|month|week)\b|오늘|어제|이번|지난", re.I)


def _nguon(r):
    return dict(kv.split("=", 1) for kv in r["nguon_kho"].split("; ")) if r["nguon_kho"] else {}


def _o(dap_an):
    """dap_an_so -> list cac dong, moi dong list (cot, gia)."""
    return [[tuple(kv.split("=", 1)) for kv in d.split("; ")] for d in dap_an.split(" | ")] if dap_an else []


def luat_noi_dung(rows):
    """Luat noi dung tester them. Tra list (ten, dat?)."""
    ca = []

    def check(ten, cond):
        ca.append((ten, bool(cond)))

    for r in rows:
        rid, loai, sql, nm = r["id"], r["loai"], r["sql"], r["nha_may"]
        tien = r["ma_goc"].split("-")[0]
        check("%s ma_goc %s khop vai tro %s" % (rid, r["ma_goc"], r["vai_tro"]),
              TIEN_TO_VAI.get(tien) == r["vai_tro"])
        if loai in goc.CO_SQL:
            ma = MA_NM.get(nm, ())
            khac = {"FAC01", "DJVN1"} - set(ma)
            check("%s SQL loc dung nha may %s" % (rid, nm),
                  ma and all("'%s'" % x in sql for x in ma) and not any("'%s'" % x in sql for x in khac))
            check("%s nguon_kho dung schema cua %s" % (rid, nm),
                  sorted(_nguon(r)) == sorted(goc.NHA_MAY.get(nm, ("?",))))
            if "fact_loss_time" in sql:
                check("%s dung: tach scope + chi doan hop le" % rid, "scope" in sql and "is_valid" in sql)
            if "fact_defect" in sql:
                check("%s loi: tach level (product/part)" % rid, re.search(r"\blevel\b", sql) is not None)
            check("%s cau %s co moc thoi gian" % (rid, loai), MOC.search(r["cau_hoi"]) is not None)
            check("%s ky = thang da dong" % rid, r["ky"] in goc.KY_DONG)
            # de khong lo so dap an: so >= 3 chu so trong dap_an_so khong duoc dung tro trong cau hoi
            tok_cau = set(re.findall(r"(?<![\w.,])\d[\d.,]*(?![\w])", r["cau_hoi"]))
            lo = []
            for dong in _o(r["dap_an_so"]):
                for k, v in dong:
                    if re.fullmatch(r"-?\d+(\.\d+)?", v or "") and len(v.replace("-", "").replace(".", "")) >= 3:
                        if v in tok_cau or v.replace(".", ",") in tok_cau:
                            lo.append("%s=%s" % (k, v))
            check("%s cau hoi khong lo so dap an %s" % (rid, lo[:3]), not lo)
            # moi o dap_an deu 'cot=gia', khong lan dau phan cach trong gia tri
            check("%s dap_an_so tach duoc cot=gia" % rid,
                  all(len(kv) == 2 and kv[0] and not kv[0].startswith("bc_") for d in _o(r["dap_an_so"]) for kv in d))
        else:
            check("%s cau %s khong co sql/ky/nguon" % (rid, loai), not sql and not r["ky"] and not r["nguon_kho"])
            check("%s cau %s co bang_chung" % (rid, loai), len(r["bang_chung"].strip()) >= 20)
            if loai == "hoi_lai":
                check("%s hoi_lai: cau KHONG co moc thoi gian" % rid, MOC.search(r["cau_hoi"]) is None)
                check("%s hoi_lai: dap an 'hỏi lại'" % rid, r["dap_an_so"] == goc.DAP_AN_HOI_LAI)
            else:
                check("%s chua_co: dap an 'chưa có dữ liệu'" % rid, r["dap_an_so"] == goc.DAP_AN_CHUA_CO)
                check("%s chua_co: bang_chung neu B27 / bang chua nap" % rid,
                      re.search(r"B27|chưa nạp|chưa có", r["bang_chung"]) is not None)
    return ca


def neo_so(rows):
    ca, bo_qua = [], []
    by = {r["id"]: r for r in rows}
    for rid, can in NEO.items():
        r = by.get(rid)
        if r is None:
            ca.append(("%s neo: co trong CSV" % rid, False))
            continue
        ng = _nguon(r)
        if any(ng.get(k) != NGUON_DA_DOI_CHIEU[k] for k in ng):
            bo_qua.append(rid)
            continue
        for o in can:
            ca.append(("%s neo so tester: %s" % (rid, o[:70]), o in r["dap_an_so"]))
    return ca, bo_qua


def ca_bo_kiem(m):
    """Ca co tinh lam hong — ham kiem phai bat (hoac phai KHONG bao nham)."""
    ca = []

    def check(ten, cond):
        ca.append((ten, bool(cond)))

    ok = ("SELECT sum(s.qty) AS san_luong, count(*) AS bc_dong FROM core.fact_production_scan s "
          "WHERE s.factory = 'FAC01' ORDER BY 1")
    check("sql hop le dat", m.kiem_sql(ok) == [])
    check("select/**/* bi chan", any("select *" in e for e in m.kiem_sql(ok.replace("sum(s.qty)", "/**/*", 1).replace(" AS san_luong", ""))))
    check("SELECT xuong dong * bi chan", any("select *" in e for e in m.kiem_sql("SELECT\n*" + ok[len("SELECT sum(s.qty) AS san_luong"):])))
    check("sql rong / chi khoang trang", m.kiem_sql("   \n") == ["sql rong"])
    check("sql tieng Han trong chuoi khong bi bao nham", m.kiem_sql(ok.replace("'FAC01'", "'FAC01' AND '오늘' <> ''")) == [])
    check("so am / -0 trong SQL khong bi bao nham", m.kiem_sql(ok.replace("ORDER BY 1", "AND s.qty > -0 ORDER BY 1")) == [])
    check("'DELETED' trong chuoi khong bi bao nham",
          m.kiem_sql(ok.replace("'FAC01'", "'FAC01' AND 'DELETED' <> 'x'")) == [])
    check("UPDATE that bi chan", any("update" in e for e in m.kiem_sql("WITH a AS (UPDATE core.fact_defect SET qty=0 RETURNING 1 AS bc_x) SELECT 1 FROM a ORDER BY 1")))
    check("bang raw mes_raw bi chan", any("mes_raw" in e for e in m.kiem_sql(ok.replace("core.fact_production_scan", "core.fact_production_scan, mes_raw.t_x"))))
    check("thieu ORDER BY bi bat", any("ORDER BY" in e for e in m.kiem_sql(ok.replace(" ORDER BY 1", ""))))
    # dinh dang so
    check("dinh_dang NULL", m.dinh_dang(None) == "NULL")
    check("dinh_dang so am giu dau", m.dinh_dang("-12.50") == "-12.5")
    check("dinh_dang -0.000 -> 0", m.dinh_dang("-0.000") == "0")
    check("dinh_dang 0 giu 0", m.dinh_dang("0") == "0" and m.dinh_dang("0.000") == "0")
    check("dinh_dang chu Han giu nguyen", m.dinh_dang("불량 12.0") == "불량 12.0")
    check("dinh_dang ngay 2026-12-31 giu nguyen", m.dinh_dang("2026-12-31") == "2026-12-31")
    # luat cau
    base = {"id": "X1", "vai_tro": "giam_doc", "ma_goc": "GD-01", "nha_may": "TMS", "cau_hoi": "q", "loai": "so",
            "ky": "2026-08", "sql": ok, "cach_doc": "x"}
    check("cau so hop le dat", m.kiem_case(dict(base)) == [])
    for ky in ("2026-09", "2026-12", "2027-01", "2025-12", "", None, "08/2026"):
        check("ky %r (thang mo / ranh gioi nam) bi chan" % (ky,), m.kiem_case(dict(base, ky=ky)) != [])
    for nm in ("FAC01", "DJVN1", "tms", "FAC02", "", "TMS + DJVN"):
        check("nha_may la %r bi chan" % nm, m.kiem_case(dict(base, nha_may=nm)) != [])
    for vt in ("Giam_doc", "director", "", "qc"):
        check("vai_tro la %r bi chan" % vt, m.kiem_case(dict(base, vai_tro=vt)) != [])
    check("hoi_lai co ky 2026-08 bi chan",
          m.kiem_case(dict(base, loai="hoi_lai", sql="", bang_chung="thieu moc", ky="2026-08")) != [])
    check("chua_co thieu bang_chung bi chan", m.kiem_case(dict(base, loai="chua_co_du_lieu", sql="", ky=None)) != [])
    # trung cau: Anh hoa/thuong, Han NFD, khoang trang U+3000
    check("trung cau tieng Anh khac hoa thuong",
          m.chuan_cau("OEE by line in August 2026?") == m.chuan_cau("oee BY line in  august 2026?"))
    han = "8월 2026 라인별 불량률은?"
    check("trung cau tieng Han NFC/NFD", m.chuan_cau(han) == m.chuan_cau(unicodedata.normalize("NFD", han)))
    check("trung cau khoang trang U+3000", m.chuan_cau("tháng 8　TMS") == m.chuan_cau("tháng 8 TMS"))
    check("cau vi khac dau khong trung", m.chuan_cau("Tháng 8 dừng máy") != m.chuan_cau("Tháng 8 dung may"))
    # bo 30 cau: trong / 31 cau / trung id
    check("bo trong bi chan", any("30" in e for e in m.kiem_bo([])))
    # doc ket qua psql
    hdr = '"nguon_tms","nguon_djvn"\n'
    t = "nguon_tms,nguon_djvn\na,b\n"
    try:
        m.doc_ket_qua(t + "x,bc_y\n1,2\n" + "nguon_tms,nguon_djvn\na,c\n")
        check("kho DJVN doi giua chung -> loi", False)
    except m.LoiSQL:
        check("kho DJVN doi giua chung -> loi", True)
    try:
        m.doc_ket_qua(t + "x,bc_y\n1,2,3\n" + t)
        check("dong thua cot -> loi", False)
    except m.LoiSQL:
        check("dong thua cot -> loi", True)
    try:
        h, rr, _ = m.doc_ket_qua(t + 'x,bc_y\n"a\nb, c",2\n' + t)
        check("o co xuong dong + dau phay doc dung", rr == [["a\nb, c", "2"]])
    except m.LoiSQL:
        check("o co xuong dong + dau phay doc dung", False)
    del hdr
    try:
        m.doc_ket_qua("")
        check("ket qua rong -> loi", False)
    except m.LoiSQL:
        check("ket qua rong -> loi", True)
    # bang trong (0 dong) qua dung_dong
    c0 = dict(base, id="D99")
    try:
        m.dung_dong(c0, lambda s: (["x", "bc_y"], [], {"core_tms": "a", "core_djvn": "b"}))
        check("0 dong -> loi, khong ghi o rong", False)
    except m.LoiSQL:
        check("0 dong -> loi, khong ghi o rong", True)
    try:
        m.dung_dong(c0, lambda s: (["x", "bc_y"], [["1", "2"]], {"core_tms": "", "core_djvn": "b"}))
        check("schema khong ghi chu ban sao -> loi", False)
    except m.LoiSQL:
        check("schema khong ghi chu ban sao -> loi", True)
    return ca


def ghi_nhan(m):
    """Lo hong da biet (NEN SUA SAU) — in, khong tinh loi. Tra list mo ta lo hong con ton tai."""
    out = []
    # 1. _bo_chuoi bo chu thich TRUOC chuoi: '--' trong chuoi nuot phan con lai cua dong -> cot cam lot
    s = "SELECT '--' AS a, x.password,\n1 AS bc_x FROM core.fact_defect x ORDER BY 1"
    if not any("password" in e for e in m.kiem_sql(s)):
        out.append("kiem_sql: chuoi '--' (hoac '/*') an cot cam o phan sau dong (_bo_chuoi bo chu thich truoc chuoi)")
    # 2. ORDER BY chi nam trong string_agg van qua luat 'co ORDER BY'
    s = ("SELECT x.line_code, string_agg(x.symptom_code, ',' ORDER BY x.symptom_code) AS bc_x "
         "FROM core.fact_defect x GROUP BY 1")
    if m.kiem_sql(s) == []:
        out.append("kiem_sql: ORDER BY chi trong string_agg/over() van dat — thu tu dong khong co dinh")
    # 3. SELECT ALL *
    if not any("select *" in e for e in m.kiem_sql("SELECT ALL * , 1 AS bc_x FROM core.fact_defect ORDER BY 1")):
        out.append("kiem_sql: SELECT ALL * / DISTINCT ON (..) * lot luat cam select *")
    # 4. ma dang so thap phan bi cat 0
    if m.dinh_dang("0101.10") != "0101.10":
        out.append("dinh_dang: ma dang '0101.10' (bin/ma vat tu) bi doi thanh %r" % m.dinh_dang("0101.10"))
    # 5. REPEATABLE READ: obj_description truoc/sau cung snapshot -> kiem 'kho doi giua chung' khong bao gio bat
    if "REPEATABLE READ" in m.boc_lenh("SELECT 1", 5):
        out.append("boc_lenh: REPEATABLE READ lam nguon truoc/sau luon bang nhau (cung snapshot) — dung READ COMMITTED")
    return out


def dot_bien_du_lieu(rows):
    """Doi CSV trong bo nho -> luat tester phai do."""
    import copy
    kq = []

    def song_sot(ten, rs, ham):
        kq.append((ten, all(ok for _, ok in ham(rs))))

    rs = copy.deepcopy(rows)
    r = next(x for x in rs if x["id"] == "D28")
    r["dap_an_so"] = r["dap_an_so"].replace("phut_dung_line=2970", "phut_dung_line=2907")
    song_sot("doi so D28", rs, lambda x: neo_so(x)[0])
    rs = copy.deepcopy(rows)
    r = next(x for x in rs if x["id"] == "D09")
    r["sql"] = r["sql"].replace("'DJVN1'", "'FAC01'")
    song_sot("D09 loc nham nha may", rs, luat_noi_dung)
    rs = copy.deepcopy(rows)
    r = next(x for x in rs if x["id"] == "D19")
    r["sql"] = r["sql"].replace("is_valid", "true")
    song_sot("D19 bo is_valid", rs, luat_noi_dung)
    rs = copy.deepcopy(rows)
    r = next(x for x in rs if x["id"] == "D06")
    r["cau_hoi"] = r["cau_hoi"].replace("?", " (BA00 làm 6776 trên 6800)?")
    song_sot("D06 lo so dap an trong cau", rs, luat_noi_dung)
    rs = copy.deepcopy(rows)
    r = next(x for x in rs if x["id"] == "D04")
    r["cau_hoi"] = r["cau_hoi"].replace("?", " tháng 8/2026?")
    song_sot("hoi_lai co moc thoi gian", rs, luat_noi_dung)
    rs = copy.deepcopy(rows)
    r = next(x for x in rs if x["id"] == "D09")
    r["vai_tro"] = "giam_doc"
    song_sot("MH gan nham vai tro", rs, luat_noi_dung)
    rs = copy.deepcopy(rows)
    r = next(x for x in rs if x["id"] == "D28")
    r["nguon_kho"] = "core_tms=raw_tms_20261005"
    song_sot("D28 nguon_kho thieu DJVN", rs, luat_noi_dung)
    return kq


DOT_BIEN_MA = [
    ("bo kiem ky thang dong", "        if ky not in KY_DONG:", "        if False:"),
    ("bo chu thuong trong chuan_cau", '.strip().lower()', '.strip()'),
    ("bo kiem so cot moi dong", "        if len(r) != len(header):", "        if False:"),
    ("NULL thanh rong", '        return "NULL"', '        return ""'),
    ("bo kiem nha_may", "    if c.get(\"nha_may\") not in NHA_MAY:", "    if False:"),
    ("bo -0 -> 0", '    if s in ("-0", "-0.0"):', '    if False:'),
    ("chap nhan 0 dong", "        if not rows:\n            raise", "        if False:\n            raise"),
]


def chay_dot_bien_ma():
    """Chep dung_lop_d.py vao mkdtemp, sua, nap lai, chay ca_bo_kiem: moi dot bien phai lam it nhat 1 ca do."""
    src = open(SRC_PATH, encoding="utf-8").read()
    kq = []
    tam = tempfile.mkdtemp(prefix="b11c_tester_")
    try:
        for i, (ten, cu, moi) in enumerate(DOT_BIEN_MA):
            if cu not in src:
                kq.append((ten, None))
                continue
            p = os.path.join(tam, "db_%d.py" % i)
            with open(p, "w", encoding="utf-8") as f:
                f.write(src.replace(cu, moi, 1))
            spec = importlib.util.spec_from_file_location("db_%d" % i, p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            kq.append((ten, all(ok for _, ok in ca_bo_kiem(mod))))
    finally:
        shutil.rmtree(tam)
    return kq


def main():
    rows = goc.doc_csv(goc.CSV_PATH)
    ca = []
    ca += luat_noi_dung(rows)
    n, bo_qua = neo_so(rows)
    ca += n
    ca += ca_bo_kiem(goc)
    for ten, song in dot_bien_du_lieu(rows):
        ca.append(("dot bien du lieu bi bat: " + ten, not song))
    for ten, song in chay_dot_bien_ma():
        if song is None:
            ca.append(("dot bien ma '%s': khong tim thay doan ma" % ten, False))
        else:
            ca.append(("dot bien ma bi bat: " + ten, not song))
    sai = 0
    for ten, ok in ca:
        if not ok:
            sai += 1
            print("SAI  " + ten)
    if bo_qua:
        print("BO QUA neo so (CSV dung tu ban kho khac): " + ", ".join(bo_qua))
    for g in ghi_nhan(goc):
        print("GHI NHAN (NEN SUA SAU, khong tinh loi): " + g)
    tong = len(ca)
    print("%d/%d ca dung" % (tong - sai, tong))
    print("DAT — 0 loi" if not sai else "HONG — %d loi" % sai)
    return 1 if sai else 0


if __name__ == "__main__":
    sys.exit(main())
