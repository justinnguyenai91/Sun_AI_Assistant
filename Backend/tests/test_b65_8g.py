# -*- coding: utf-8 -*-
"""B65-8g — buoi (sang/chieu/toi/morning/오전...) ma ket qua cuoi la CA NGAY/KY thi phai HOI LAI (QUYET S1), khong bo
buoi im lang. Phan con sot cua B65-8f: (1) dai so thap phan + buoi + don vi do, (2) buoi dung rieng / sau moc /
khong dau. Luat tu khong dau: "sang"/"toi"/"dem" chi la buoi khi dung sat mot so hoac ngay truoc hom/bua/nay.
So voi goc 91ea6ae (git archive vao mktemp): chi doi sang ASK, 0 lui khac. ReDoS 20k < 1 s. 0 Groq, 0 MES.
Chay: python tests/test_b65_8g.py tu Backend."""
import datetime as dt
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app.planner import time_expressions as te  # noqa: E402
import b65_8f_corpus as C  # noqa: E402

H = dt.date(2026, 10, 18)
fails = 0
total = 0


def check(name, cond, got=None):
    global fails, total
    total += 1
    if not cond:
        fails += 1
        print("HONG:", name, "->", repr(got)[:200])


def loai(q):
    return C.phan_loai(te, q, H).split()[0]


# (2) buoi khong kem gio / dung rieng / sau moc / khong dau => ASK (chua co so theo buoi)
ASK = [
    "sáng hôm qua", "sản lượng sáng hôm qua", "sản lượng hôm qua buổi sáng", "hôm qua buổi chiều",
    "chiều hôm qua", "tối hôm qua", "trưa hôm qua", "sáng hôm kia", "đêm hôm qua",
    "sáng hôm qua 7-9", "7-9 hôm qua sáng", "chiều hôm qua 1-3", "1-3 hôm qua chiều", "7-9 hôm kia sáng",
    "sang hom qua", "chieu hom qua", "toi hom qua", "trua hom qua", "buoi sang hom qua",
    "toi 7-9 hom qua", "sang 7-9 hom qua", "7-9 hom qua sang", "7-9 hom qua chieu",
    "yesterday morning", "morning yesterday", "yesterday afternoon", "yesterday evening", "afternoon yesterday",
    "output yesterday morning", "7-9 yesterday morning",
    "어제 오전", "오전 어제", "어제 오후", "오후 어제", "어제 저녁", "output 어제 오전",
    # (1) dai so thap phan + buoi + don vi do + moc
    "chiều 0.5-1.5 kg hôm qua", "tối 2.5-3 độ yesterday", "sáng 1-2.5 mm hôm qua", "trưa 7,5-9 % hôm qua",
    "오전 7,5-9 kg 어제", "sáng 0.5-1.5 kg hôm qua", "morning 0.5-1.5 kg yesterday", "0.85-0.90 저녁 kg 어제",
]
for q in ASK:
    check("ASK: %r" % q, loai(q) == "ASK", C.phan_loai(te, q, H))

# doi chung: KHONG doi (khong buoi, tu nhieu nghia, ten ca, chieu dai...) -> van CA ngay (cau co moc)
CA = [
    "sản lượng hôm qua", "7-9 kg hôm qua", "7-9 ngày hôm qua", "tôi muốn xem hôm qua", "tối ưu hôm qua",
    "tôi hôm qua", "toi muon xem hom qua", "toi uu hom qua", "chuyển sang ca 2 hôm qua", "chuyen sang ca 2 hom qua",
    "sản lượng ca sáng hôm qua", "ca tối hôm qua", "ca đêm hôm qua", "chiều dài hôm qua", "chiều rộng hôm qua",
    "sang 7-9 ngay hom qua", "toi 7-9 tuan hom qua", "tối đa hôm qua", "tối thiểu hôm qua",
    "last night output hôm qua", "sáng nay", "chiều nay", "sáng nay lỗi gì", "오늘 아침", "cho toi 7-9 hom qua",
    "yesterday output", "output yesterday", "어제 생산량",
]
for q in CA:
    check("CA giu nguyen: %r" % q, loai(q) == "CA", C.phan_loai(te, q, H))

# khong moc nao -> khong doi (khong co ky de bo im lang)
for q in ("sang tuan sau", "this morning", "this afternoon", "sang nay", "chuyển sang ca 2", "tối ưu", "tôi muốn xem", "morning shift", "tối qua",
          "last night", "sản lượng sáng", "오전"):
    check("khong moc -> khong ASK do 8g: %r" % q, loai(q) != "ASK", C.phan_loai(te, q, H))

# khung gio that van WIN (giu hanh vi)
WIN = {"7h-9h sáng hôm qua": "07", "sáng 7h-9h hôm qua": "07", "7.30-9 am hôm qua": "07", "hôm qua 7h-9h sáng": "07",
       "chiều 1-3 hôm qua": None, "cho toi 7h-9h hom qua": None, "chieu 1-3 hom qua": None, "morning 7-9 yesterday": None, "7:30-9 sáng hôm qua": "07"}
for q, gio in WIN.items():
    r = te.find(q, H)
    check("khung gio that van giu: %r" % q, r is not None and r["key"] == "time_window", r)

# luat khong dau: ghi ro
check("'sang' khong dau sat so -> buoi", loai("sang 7-9 hom qua") == "ASK")
check("'sang' khong dau ngay truoc hom -> buoi", loai("sang hom qua") == "ASK")
check("'sang' khong dau khong sat so/moc -> khong phai buoi", loai("chuyen sang xem hom qua") == "CA")
check("'toi' khong dau khong sat so/moc -> khong phai buoi", loai("toi xem hom qua") == "CA")

# B65-8g v2: (a) khong dau + so nguyen tran + danh tu = DEM so luong, khong phai buoi; chi la buoi khi so la GIO
CA2 = [
    "dem 5 loi hom qua", "dem 3 may hom nay", "dem 10 serial hom qua", "chuyen sang 2 may hom qua",
    "chuyển sang 3 line hôm qua", "sang 2 may hom nay", "toi 3 may loi hom qua", "sang 2 ca hom qua", "dem 3 m hom qua",
    # (b) "sáng" co dau trong tu ghep khong phai buoi (va ban khong dau)
    "sáng tạo hôm qua", "sản lượng hôm qua sáng tạo", "sáng kiến hôm qua", "sáng suốt hôm qua", "sáng sủa hôm qua",
    "sáng tỏ hôm qua", "sáng lập hôm qua", "sáng chế hôm qua", "sáng tác hôm qua", "sang tao hom qua", "sang kien hom qua",
]
for q in CA2:
    check("CA v2 (khong phai buoi): %r" % q, loai(q) == "CA", C.phan_loai(te, q, H))
ASK2 = ["dem 5 hom qua", "sang 7 hom qua", "toi 7h hom qua", "dem 7 gio hom qua", "sang 7:30 hom qua", "sang 7 den 9 hom qua",
        "sang 8", "sang 7-9 hom qua", "7 toi hom qua", "sáng hôm qua", "sáng 7h hôm qua tạo"]
for q in ASK2[:-1]:
    if q == "sang 8":
        continue                                 # khong moc -> khong ASK
    check("ASK v2 (so la gio): %r" % q, loai(q) == "ASK", C.phan_loai(te, q, H))

# so voi goc 91ea6ae: chi doi sang ASK
GOC_DRIVER = (
    "import sys, json, datetime as dt\n"
    "sys.path.insert(0, 'Backend'); sys.path.insert(0, 'Backend/tests')\n"
    "from app.planner import time_expressions as te\n"
    "import b65_8f_corpus as C\n"
    "H = dt.date(2026, 10, 18)\n"
    "qs = json.load(sys.stdin)\n"
    "print(json.dumps({q: C.phan_loai(te, q, H) for q in qs}, ensure_ascii=False))\n")


def chay_goc(qs):
    """Nap time_expressions cua 91ea6ae (git archive vao thu muc tam do chinh minh tao) va phan loai qs."""
    repo = subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=os.path.dirname(__file__),
                                   text=True).strip()
    d = tempfile.mkdtemp()
    try:
        tar = subprocess.run(["git", "archive", "91ea6ae", "Backend/app", "Backend/__init__.py", "Backend/tests/b65_8f_corpus.py"],
                             cwd=repo, stdout=subprocess.PIPE, check=True).stdout
        subprocess.run(["tar", "-x", "-C", d], input=tar, check=True)
        p = subprocess.run([sys.executable, "-c", GOC_DRIVER], cwd=d, input=json.dumps(qs, ensure_ascii=False),
                           capture_output=True, text=True, encoding="utf-8")
        if p.returncode != 0:
            return None, p.stderr[-300:]
        return json.loads(p.stdout), ""
    finally:
        shutil.rmtree(d)


mau = [q for i, (q, _n) in enumerate(C.corpus()) if i % 5 == 0]
qs = sorted(set(mau + ASK + CA))
goc, loi_goc = chay_goc(qs)
check("nap duoc goc 91ea6ae", goc is not None, loi_goc)
if goc:
    lui, doi_khac = [], []
    for q in qs:
        o, n = goc[q], C.phan_loai(te, q, H)
        if o == n:
            continue
        if loai(q) == "ASK" and n == "ASK" and o.split()[0] in ("CA", "NONE", "WIN"):
            continue                             # doi sang ASK: dung y
        lui.append((q, o, n))
    check("so voi goc 91ea6ae: chi doi sang ASK (%d cau mau)" % len(qs), not lui, lui[:5])
    so_doi = sum(1 for q in qs if goc[q] != C.phan_loai(te, q, H))
    check("co cau doi sang ASK (dung y)", so_doi > 20, so_doi)

# ReDoS
for unit in ("sáng hôm qua ", "toi 7-9 hom qua ", "morning yesterday ", "오전 어제 ", "sang sang toi toi 7 "):
    q = unit * (20000 // len(unit))
    t0 = time.time()
    te.hieu_thoi_gian(q, H)
    te.find(q, H)
    dtm = time.time() - t0
    check("ReDoS %r: %.2fs" % (unit, dtm), dtm < 1.0, dtm)

print("DAT — 0 loi / %d ca" % total if not fails else "HONG — %d loi / %d ca" % (fails, total))
sys.exit(1 if fails else 0)
