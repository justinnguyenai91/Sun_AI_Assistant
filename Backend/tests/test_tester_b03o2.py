# -*- coding: utf-8 -*-
"""Kiem thu doc lap B03o2 / B03g2 / B05c (tester, 25/09). Chay: cd Backend && ../.venv/bin/python tests/test_tester_b03o2.py

Phan thuan: build_sun_core._check_forbidden voi ten cot hoa / khoang trang / tab (columns() gia lap).
Phan docker: container tam sun_test_<ngau nhien> (IMAGE sun-postgres), nap core_05_util.sql vao schema mes_core_new,
goi clean_text, kiem tinh idempotent (phep kiem cua --check) va bieu thuc khoang trang cua core_93. Khong dung sun_dw, khong dung _data. Container tu tao thi tu xoa (docker rm
dung ten do). Ca "LOI" la lo hong da tim thay: DAT khi ma da sua.
"""
import io
import os
import secrets
import subprocess
import sys

BACKEND = os.getcwd()
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "tests"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.dw import build_core as bc  # noqa: E402
from app.dw import build_sun_core as bsc  # noqa: E402
from _fact_base import IMAGE, docker_ok, wait_container  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


# ---- B03g2: cot cam, ten hoa / khoang trang / tab / ten gan giong
_fake = {
    "core_tms": {"fact_defect": [("I_PHONE", "text"), ("defect_id", "bigint")],
                 "fact_stock_move": [("\tRemark ", "text"), ("remark_code", "text")],
                 "fact_loss_time": [("remark", "text"), ("I_Phone_2", "text")]},
    "core_djvn": {"fact_defect": [(" i_email\n", "text")], "dim_material": [("Password", "text")]},
}
_orig = bsc.columns
bsc.columns = lambda s: _fake.get(s, {})
try:
    got = bsc._check_forbidden(["core_tms", "core_djvn"])
finally:
    bsc.columns = _orig
check("cot cam: I_PHONE (hoa) bi bat", "cot cam core_tms.fact_defect.I_PHONE" in got)
check("cot cam: '\\tRemark ' rieng fact_stock_move bi bat", any("fact_stock_move.\tRemark" in e for e in got))
check("cot cam: remark o fact_loss_time KHONG bat (chi cam rieng fact_stock_move)",
      not any("fact_loss_time.remark" in e for e in got) or "remark" in bc.FORBIDDEN_BY_TABLE.get("fact_loss_time", ()))
check("cot cam: ten gan giong (I_Phone_2, remark_code) KHONG bat",
      not any(("I_Phone_2" in e) or ("remark_code" in e) for e in got))
check("cot cam: ' i_email\\n' va Password o djvn bi bat",
      any("core_djvn.fact_defect. i_email" in e for e in got) and "cot cam core_djvn.dim_material.Password" in got)
check("cot cam: bang trong / schema la -> []", bsc._check_forbidden([]) == [] and bsc._check_forbidden(["khong_co"]) == [])

# ---- phan docker
PH = "[so-dien-thoai]"
# (dau vao, ket qua mong doi). Nhom "LOI" la lo hong tester tim thay -> SAI cho toi khi ma sua.
DUNG = (
    ("010.1234.5678", PH), ("010 1234 5678", PH), ("+82-10-1234-5678", PH), ("(+82)10 1234 5678", PH),
    ("(010-1234-5678)", "(" + PH + ")"), ("전화:010-1234-5678", "전화:" + PH), ("010\t1234\t5678", PH),
    ("+82(0)10-1234-5678", PH), ("(+82)010-1234-5678", PH), ("010-1234-5678;010-2222-3333", PH + ";" + PH),
    ("tel.010-1234-5678", "tel." + PH),
    # so lieu giu nguyen
    ("PO 010-1234-56789", "PO 010-1234-56789"), ("qty 01012345678.5", "qty 01012345678.5"),
    ("0.01012345678", "0.01012345678"), ("010 1234 5678 999", "010 1234 5678 999"),
    ("010-1234-5678-0001", "010-1234-5678-0001"), ("KR010-1234-5678", "KR010-1234-5678"),
    ("0010-1234-5678", "0010-1234-5678"), ("01012345678901", "01012345678901"), ("2010-1234-5678", "2010-1234-5678"),
    ("https://a.b/c?x=010-1234-5678", "https://a.b/c?x=010-1234-5678"),
)
LOI = (
    # am tinh gia: chu Han dinh lien truoc/sau so ([:alpha:] gom Hangul) -> lot so may
    ("전화010-1234-5678", "전화" + PH), ("010-1234-5678번", PH + "번"), ("01012345678입니다", PH + "입니다"),
    ("연락처 010-1234-5678입니다", "연락처 " + PH + "입니다"),
    # am tinh gia: so tach nhom bang '-' ma sau la so luong cach bang dau cach -> <G> giu ca khoi
    ("010-1234-5678 150 pcs", PH + " 150 pcs"),
    # am tinh gia: ten + '-'/'_' dinh truoc so (chan vi coi la ma lo)
    ("김부장-010-1234-5678", "김부장-" + PH), ("김부장_010-1234-5678", "김부장_" + PH),
    # duong tinh gia: URL (giu link B03o3) voi '#', '+', ':' , '.' truoc 010
    ("http://a.b/#010-1234-5678", "http://a.b/#010-1234-5678"),
    ("http://a.b/?q=a+010-1234-5678", "http://a.b/?q=a+010-1234-5678"),
    ("http://a.b/p.01012345678", "http://a.b/p.01012345678"),
    # duong tinh gia: ma lo cach bang dau cach (LOT-010... dinh gach thi giu)
    ("LOT 010-2026-0001", "LOT 010-2026-0001"),
    # coder vong 2 (quyet dinh dieu phoi 25/09): URL giu nguyen ca token (B03o3), ma lo co nam, duoi tep, nhom so them
    ("xem https://docs.google.com/spreadsheets/d/1Ab-010-1234-5678/edit nhe",
     "xem https://docs.google.com/spreadsheets/d/1Ab-010-1234-5678/edit nhe"),
    ("www.a.com/010-1234-5678", "www.a.com/010-1234-5678"), ("https://x.y/?p=0912345678", "https://x.y/?p=0912345678"),
    ("goi 010-1234-5678 hoac xem https://a.b/c", "goi " + PH + " hoac xem https://a.b/c"),
    ("lot 01020260917", "lot 01020260917"), ("file 01012345678.pdf", "file 01012345678.pdf"),
    ("SN 010 1234 5678 9", "SN 010 1234 5678 9"), ("010.1234.5678 150 pcs", PH + " 150 pcs"),
    ("010-1234-5678,010-2222-3333", PH + "," + PH), ("LOT-010-1234-5678", "LOT-010-1234-5678"),
    ("a#010-1234-5678", "a#010-1234-5678"), ("a+010-1234-5678", "a+010-1234-5678"),
)
# Tester vong 3 (25/09): lo hong con lai sau b1dad07. SAI cho toi khi ma sua hoac chu san pham chot giu.
VONG3 = (
    # hai so may noi bang '/' hoac '+' (cach ghi "HP 010-.../010-..." rat thuong): so thu hai lot vi <LAT> gom chu so
    ("010-1234-5678/010-2222-3333", PH + "/" + PH), ("010-1234-5678+010-2222-3333", PH + "+" + PH),
    ("0912345678+82 10-1234-5678", PH + PH),
    # di dong that 010-2010..2029-xxxx (ca +82) bi coi la ma co nam du khong co tien to LOT/SN/PN
    ("goi 010-2024-5678", "goi " + PH), ("전화 010-2012-3456", "전화 " + PH), ("+82-10-2024-5678", PH),
    # hoi quy so voi vong 1 (luat "cung mot dau tach"): vong 1 da che hai dang nay
    ("010 12345678", PH), ("0101234 5678", PH),
    # B05d: tien to ma / chu + [-_/=#+] CHI chan so Han; so VN giu bien nhu 4143dfc (PO#/po/LOT:/x= + so VN van che)
    # coder vong 3 (quyet dinh dieu phoi): so di dong luon che tru tien to ma (LOT/SN/S/N/PN/P/N/PO/lo/로트, dung dau
    # tu, toi da 2 ky tu [ :#.-]) hoac chu Latin + [-_/=#+]; che toi diem co dinh
    ("010-1234-5678_0912345678", PH + "_" + PH), ("0912 345 678 0912-345-678", PH + " " + PH),
    ("0912 345 678#010-1234-5678번", PH + "#" + PH + "번"),
    ("S/N: 01012345678", "S/N: 01012345678"), ("PO#0912345678", "PO#" + PH), ("po 0912 345 678", "po " + PH),
    ("lô 010-1234-5678", "lô 010-1234-5678"), ("로트 010-1234-5678", "로트 010-1234-5678"),
    ("P/N-01012345678", "P/N-01012345678"), ("LOT:0912345678", "LOT:" + PH),
    ("pilot 010-1234-5678", "pilot " + PH), ("Kapo 0912345678", "Kapo " + PH),
    ("SN   010-1234-5678", "SN   " + PH), ("a/010-1234-5678", "a/010-1234-5678"),
    ("5/010-1234-5678", "5/" + PH), ("x=0912345678", "x=" + PH),
)
# Gioi han chu san pham chap nhan (dieu phoi 25/09) — GHI NHAN, khong SAI: in ket qua de theo doi
# Tester vong 4 (25/09): HOI QUY so voi clean_text truoc B05c (4143dfc che het cac ca nay): luat "chu cai + [-_/=#+]"
# va "tien to ma" cua 29e7ff0 ap ca cho so VN. Sua hep: hai luat chi ap cho nhanh 010 (Han), nhanh VN giu <L> cu.
VONG4 = (
    ("SĐT-0912345678", "SĐT-" + PH), ("ĐT-0912345678", "ĐT-" + PH), ("sdt_0912345678", "sdt_" + PH),
    ("Tel-0912345678", "Tel-" + PH), ("Hotline-0912345678", "Hotline-" + PH), ("PO 0912345678", "PO " + PH),
    ("anh Nam-0912345678", "anh Nam-" + PH), ("Nam_0912.345.678", "Nam_" + PH), ("Nam/0912345678", "Nam/" + PH),
    ("zalo-0912345678", "zalo-" + PH), ("SĐT-0912 345 678", "SĐT-" + PH), ("ĐT/0912345678", "ĐT/" + PH),
    ("SN 0912345678", "SN " + PH), ("S/N: 0912345678", "S/N: " + PH), ("PN-0912345678", "PN-" + PH),
    ("lô 0912345678", "lô " + PH), ("PO: 0912345678", "PO: " + PH), ("Po 0912345678", "Po " + PH),
)
GHI_NHAN = ("Kim-010-1234-5678", "ĐT010-1234-5678", "010-123-4567", "011-1234-5678", "02-1234-5678",
            "http://a.b/x010-1234-5678")
# B05c vong 2: --check khong con regex rieng (CLAIM_PHONE_RX lech clean_text -> SAI oan / mu). Phep kiem moi: o da sach
# thi clean_text lai khong doi (idempotent). Moi dau vao o tren: clean_text(clean_text(s)) == clean_text(s).
RX_KHOP = ("010 1234 5678 999", "010-1234-5678 150 pcs", "(+82)10 1234 5678", "tel.010-1234-5678",
           "010  1234  5678", "김부장_010-1234-5678")
check("--check khieu nai khong con CLAIM_PHONE_RX, so core voi clean_text(raw)",
      not hasattr(bc, "CLAIM_PHONE_RX") and "clean_text(x.rv)" in __import__("inspect").getsource(bc._check_claim))


def docker_part():
    cname = "sun_test_" + secrets.token_hex(5)
    r = subprocess.run(["docker", "run", "-d", "--name", cname, "-e", "POSTGRES_USER=sun_dw",
                        "-e", "POSTGRES_PASSWORD=" + secrets.token_hex(12), "-e", "POSTGRES_DB=sun_dw", IMAGE],
                       capture_output=True, text=True)
    if r.returncode != 0:
        check("docker run: " + r.stderr.strip(), False)
        return
    try:
        if not wait_container(cname):
            check("postgres trong %s khong san sang" % cname, False)
            return
        util = open(os.path.join(BACKEND, "app/dw/sql/core_05_util.sql"), encoding="utf-8").read()

        def sql(q):
            return subprocess.run(["docker", "exec", "-i", cname, "psql", "-U", "sun_dw", "-d", "sun_dw", "-X", "-A",
                                   "-t", "-q", "-v", "ON_ERROR_STOP=1"], input=q, capture_output=True,
                                  text=True).stdout.rstrip("\n")

        sql("CREATE SCHEMA mes_core_new;\n" + util)

        def lit(s):
            return "'" + s.replace("'", "''") + "'"

        ct = lambda s: sql("SELECT mes_core_new.clean_text(%s);" % lit(s))  # noqa: E731
        for s, want in DUNG:
            got = ct(s)
            check("clean_text %r -> %r (ra %r)" % (s, want, got), got == want)
        for s, want in LOI:
            got = ct(s)
            check("LOI clean_text %r -> %r (ra %r)" % (s, want, got), got == want)
        for s, want in VONG3:
            got = ct(s)
            check("LOI vong 3 clean_text %r -> %r (ra %r)" % (s, want, got), got == want)
        for s, want in VONG4:
            got = ct(s)
            check("LOI vong 4 (hoi quy so VN so voi 4143dfc) %r -> %r (ra %r)" % (s, want, got), got == want)
        for s in GHI_NHAN:
            print("GHI NHAN (gioi han chap nhan) %r -> %r" % (s, ct(s)))
        # vong 3: clean_text che toi diem co dinh -> idempotent. Fuzz co dinh seed: ghep ngau nhien manh so may VN/Han,
        # dau tach, chu Latin/Viet/Han, tien to ma, URL, so luong; moi chuoi < 200 ky tu (o bi cat thi khong idempotent
        # theo dinh nghia — --check so voi clean_text(raw) nen khong can)
        import random as _rnd
        _g = _rnd.Random(20260925)
        parts = ("010-1234-5678", "01012345678", "010 1234 5678", "010.1234.5678", "+82 10-1234-5678", "0912345678",
                 "0912 345 678", "0912.345.678", "+84 912 345 678", "024 3812 3456", "150", "999", "1234", "2026",
                 "0.5", "LOT", "SN", "PO", "lô", "로트", "Kim", "ĐT", "전화", "번", "pcs", "https://a.b/x", "www.c.d/",
                 " ", "  ", "-", "_", "/", "+", "#", "=", ".", ",", ":", ";", "(", ")", "\t", "a", "7")
        fuzz = []
        while len(fuzz) < 300:
            s = "".join(_g.choice(parts) for _ in range(_g.randint(2, 9)))
            if len(s) < 190:
                fuzz.append(s)
        rows = sql("\nUNION ALL ".join(
            "SELECT %d || '|' || (mes_core_new.clean_text(mes_core_new.clean_text(%s)) = mes_core_new.clean_text(%s))::text"
            % (i, lit(s), lit(s)) for i, s in enumerate(fuzz)) + ";").splitlines()
        bad = [fuzz[int(r.split("|")[0])] for r in rows if r.endswith("|false")]
        check("fuzz idempotent: %d chuoi, %d tra loi, lech %r" % (len(fuzz), len(rows), bad[:5]),
              len(rows) == len(fuzz) and not bad)
        for s in RX_KHOP + tuple(x for x, _ in DUNG + LOI + VONG3):
            once = ct(s)
            twice = sql("SELECT mes_core_new.clean_text(mes_core_new.clean_text(%s));" % lit(s))
            check("clean_text idempotent (phep kiem --check): %r -> %r / %r" % (s, once, twice), once == twice)
        # B03o2: "rong thi lay ngay du phong" — o toan khoang trang (ca tab, xuong dong, NBSP, U+3000) la chua nhap.
        # Lay DUNG bieu thuc cua core_93 (khong viet lai) roi thay cot bang chuoi thu
        import re as _re
        c93 = open(os.path.join(BACKEND, "app/dw/sql/core_93_quality_claim.sql"), encoding="utf-8").read()
        m = _re.search(r"coalesce\(nullif\((regexp_replace\(iq\.open_claim_date, '[^']*', '', 'g'\)), ''\), "
                       r"iq\.checking_date\)", c93)
        check("core_93: open_claim_date iqc bo moi khoang trang bang regexp_replace", m is not None)
        m2 = _re.search(r"coalesce\(nullif\(regexp_replace\(mk\.completion_date, '[^']*', '', 'g'\), ''\), "
                        r"mk\.processing_date\)", c93)
        check("core_93: completion_date market cung bieu thuc", m2 is not None)
        expr = m.group(1) if m else "btrim(iq.open_claim_date)"
        for raw in ("  ", "\t", "\n", "\r\n", " \t ", "\u00a0", "\u3000", " \u00a0\t\u3000 "):
            e = "E'" + raw.replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r") + "'"
            got = sql("SELECT coalesce(nullif(%s, ''), '2026-09-17');" % expr.replace("iq.open_claim_date", e))
            check("o ngay %r lay ngay du phong (ra %r)" % (raw, got), got == "2026-09-17")
        got = sql("SELECT coalesce(nullif(%s, ''), '2026-09-17');" % expr.replace("iq.open_claim_date", "' 2026-05-01\t'"))
        check("o ngay co chu giu nguyen (ra %r)" % got, got == "2026-05-01")
    finally:
        subprocess.run(["docker", "rm", "-f", "-v", cname], capture_output=True)


if docker_ok():
    docker_part()
else:
    print("BO QUA phan docker: khong co docker / image")

# Dong ket theo mau run_all doc duoc ("DAT — 0 loi" / "CO LOI — N loi")
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
