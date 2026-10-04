# -*- coding: utf-8 -*-
"""Tester B56c — thu pha phan loai pham vi + sinh viec (app.ra_soat): che du lieu ca nhan dang la trong -viec.md /
-hoi.csv / .md, CSV dau phay / ngoac kep / xuong dong, LLM bia pham_vi / ma, tran 10, gop, ngay 31/12 -> 01/01,
bang trong, nha may la. Khong DB, khong Groq. Chi ghi vao tempfile.mkdtemp().
Chay: python tests/test_ra_soat_phan_loai_pha.py (tu thu muc Backend).
"""
import csv
import datetime as dt
import io
import json
import os
import shutil
import sys
import tempfile

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app import ra_soat as rs  # noqa: E402

fails = 0
n = 0


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


_i = [0]


def rec(q, ma="y_dinh_sai", gt="Hiểu sai ý", rid=None, nha_may="FAC01", nhom=("down",)):
    _i[0] += 1
    return {"request_id": rid if rid is not None else "q%d" % _i[0], "nhom": list(nhom), "cau_hoi": q,
            "nha_may": nha_may, "chan_doan": {"nguyen_nhan": ma, "giai_thich": gt, "pham_vi": None, "loi": None}}


def de_xuat(recs):
    rs.gan_pham_vi(recs)
    return rs.sinh_viec(recs)


# ============================================================================ bang trong / dau vao rong
dx = de_xuat([])
check("bang trong -> 0 viec 0 hoi 0 cam", dx["viec"] == [] and dx["hoi"] == [] and dx["cam"] == {}
      and dx["bo_qua_viec"] == 0 and dx["bo_qua_hoi"] == 0 and dx["chua_phan_loai"] == 0)
try:
    dx = de_xuat([rec(None), rec(""), rec("   ")])
    ok = True
except Exception as e:  # noqa: BLE001
    ok, dx = False, None
    print("   loi:", type(e).__name__, e)
check("cau_hoi None / rong khong vo", ok)
if dx:
    check("cau rong gop thanh mot cum hoac tach, khong mat cau", sum(v["so_cau"] for v in dx["viec"]) == 3)
dx = de_xuat([rec("sản lượng hôm qua", rid=None)])
dx["viec"][0]  # khong vo

# ============================================================================ LLM bia pham_vi / ma
r1 = rec("lương tháng này", ma="ngoai_pham_vi")
r1["chan_doan"]["pham_vi"] = "tu_lam"           # LLM / du lieu cu tu ghi pham_vi
r2 = rec("abc", ma="ma_tu_bia")                 # ma la lot qua (khong qua doc_tra_loi)
r2["chan_doan"]["pham_vi"] = "tu_lam"
r3 = rec("def", ma="cam")                        # ma trung ten nhom
dx = de_xuat([r1, r2, r3])
check("LLM ghi pham_vi tu_lam cho ngoai_pham_vi -> van cam", r1["chan_doan"]["pham_vi"] == "cam"
      and not dx["viec"] and dx["cam"].get("ngoai_pham_vi", {}).get("so_cau") == 1)
check("ma bia -> hoi, khong sinh viec", r2["chan_doan"]["pham_vi"] == "hoi" and r3["chan_doan"]["pham_vi"] == "hoi"
      and len(dx["hoi"]) == 2)
for content, mong in ((json.dumps({"nguyen_nhan": " LOI_MA ", "pham_vi": "tu_lam"}), rs.KHONG_RO),
                      (json.dumps({"nguyen_nhan": ["loi_ma"], "pham_vi": "tu_lam"}), rs.KHONG_RO),
                      (json.dumps({"pham_vi": "tu_lam"}), rs.KHONG_RO),
                      (json.dumps({"nguyen_nhan": "ngoai_pham_vi", "pham_vi": "tu_lam"}), "ngoai_pham_vi")):
    cd = rs.doc_tra_loi({"choices": [{"message": {"content": content}}]})
    check("doc_tra_loi bo pham_vi LLM (%s)" % content, cd["nguyen_nhan"] == mong and cd["pham_vi"] is None)
    x = {"cau_hoi": "x", "chan_doan": cd}
    rs.gan_pham_vi([x])
    check("pham_vi tu bang tinh (%s)" % content, cd["pham_vi"] == rs.pham_vi_cua(mong))

# ============================================================================ gop + tran
dx = de_xuat([rec("sản lượng line A hôm qua", ma="tu_dong_nghia") for _ in range(25)])
check("25 cau giong nhau -> 1 viec, so_cau 25", len(dx["viec"]) == 1 and dx["viec"][0]["so_cau"] == 25)
check("cau_khac toi da 5", len(dx["viec"][0]["cau_khac"]) == rs.CAU_KHAC_MAX)
check("request_ids du 25", len(dx["viec"][0]["request_ids"]) == 25)
dx = de_xuat([rec("sản lượng line A hôm qua", ma=m) for m in ("tu_dong_nghia", "y_dinh_sai", "loi_ma")])
check("cung cau khac ma -> 3 viec", len(dx["viec"]) == 3)
import hashlib
qs = [hashlib.sha256(str(i).encode()).hexdigest()[:24] for i in range(15)]
dx = de_xuat([rec(q, ma="loi_ma") for q in qs] + [rec(q[::-1], ma="thieu_du_lieu") for q in qs[:12]] +
             [rec("lương %d" % i, ma="ngoai_pham_vi") for i in range(30)])
check("tran 10 viec (%d, bo %d)" % (len(dx["viec"]), dx["bo_qua_viec"]),
      len(dx["viec"]) == 10 and dx["bo_qua_viec"] == 5)
check("tran 10 hoi (%d, bo %d)" % (len(dx["hoi"]), dx["bo_qua_hoi"]), len(dx["hoi"]) == 10 and dx["bo_qua_hoi"] == 2)
check("cam khong bi tran, chi dem", dx["cam"]["ngoai_pham_vi"]["so_cau"] == 30)
check("stt 1..n", [v["stt"] for v in dx["viec"]] == list(range(1, len(dx["viec"]) + 1)))

# ============================================================================ tieng Anh / Han / nha may la
dx = de_xuat([rec("What is OEE of line 3 yesterday?", ma="tu_dong_nghia", nha_may="XYZ9"),
              rec("어제 생산량 알려줘", ma="tu_dong_nghia", nha_may=None)])
check("tieng Anh / Han giu nguyen", {v["cau_hoi"] for v in dx["viec"]} ==
      {"What is OEE of line 3 yesterday?", "어제 생산량 알려줘"})
check("nha may la -> giu ma, None -> None", sorted(str(v["ca_eval"]["factory"]) for v in dx["viec"]) ==
      ["None", "XYZ9"])

# ============================================================================ che: email / sdt dang la, giai_thich
EMAILS = ["an.nguyen@dongjin.vn", "AN.NGUYEN@DONGJIN.VN", "an.nguyen%40dongjin.vn", "a+b_c-d@mail.co.kr"]
SDT = ["0912345678", "0912 345 678", "0912.345.678", "0912-345-678", "+84912345678", "+84 912 345 678",
       "84912345678", "(+84) 912 345 678", "091 234 5678", "0912\n345\n678", "0912  345  678", "0912\t345\t678"]
CHU_SO_SDT = "912345678"


recs = []
for i, s in enumerate(SDT):
    recs.append(rec("gọi %s về sản lượng ca %s" % (s, "đêm" * (i + 1)), ma="tu_dong_nghia",
                    gt="người dùng %s có email %s" % (s, EMAILS[i % 4])))
for e in EMAILS:
    recs.append(rec("gửi báo cáo cho %s nhé" % e, ma="thieu_du_lieu", gt="email %s" % e))

t = tempfile.mkdtemp(prefix="sun_test_ra_soat_pl_pha_")
try:
    # tung so rieng le: tranh false negative khi gop
    for s in SDT:
        out = rs._mot_dong("gọi %s nhé" % s)
        check("_mot_dong che sdt %r -> %r" % (s, out), "[sđt]" in out and CHU_SO_SDT not in out.replace(" ", "")
              .replace(".", "").replace("-", ""))
    for e in EMAILS:
        out = rs._mot_dong("gửi %s" % e)
        check("_mot_dong che email %r -> %r" % (e, out), "[email]" in out)

    dx = de_xuat(recs)
    rep = {"ngay": "2026-10-04", "de_xuat": dx}
    pv, ph = rs.ghi_de_xuat(t, rep)
    for p in (pv, ph):
        s = open(p, encoding="utf-8-sig").read()
        for e in EMAILS:
            check("%s khong lo email %r" % (os.path.basename(p), e), e.lower() not in s.lower())
        for sd in SDT:
            check("%s khong lo sdt %r" % (os.path.basename(p), sd), sd not in s and " ".join(sd.split()) not in s)

    # ======================================================================== CSV: dau phay, ngoac kep, xuong dong
    xau = ['a, b, "c" d', 'mở ngoặc "', "dòng 1\ndòng 2\r\ndòng 3", "tab\there", '"""', ",,,", "=1+1", "x" * 2000,
           "| ống | `code` |"]
    rec_x = [rec(q, ma="luat_nghiep_vu" if i % 2 else "khac", gt='giải thích, "trích" \n dòng') for i, q in
             enumerate(xau)]
    dx = de_xuat(rec_x)
    pv, ph = rs.ghi_de_xuat(t, {"ngay": "2026-12-31", "de_xuat": dx})
    raw = open(ph, "rb").read()
    check("csv BOM + chi LF", raw.startswith(b"\xef\xbb\xbf") and b"\r" not in raw)
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
    check("csv moi dong 10 cot (%s)" % [len(r) for r in rows], all(len(r) == 10 for r in rows))
    check("csv so dong = 1 + so hoi", len(rows) == 1 + len(dx["hoi"]))
    check("csv moi ban ghi la mot dong vat ly", raw.decode("utf-8-sig").count("\n") == len(rows))
    check("csv cau_hoi khong bat dau = + - @", all(r[4][:1] not in "=+-@" for r in rows[1:]))
    viec = open(pv, encoding="utf-8").read()
    for line in viec.splitlines():
        if line.startswith("- Dòng BACKLOG nháp:"):
            inner = line.split("`", 1)[1].rsplit("`", 1)[0]
            check("dong BACKLOG nhap khong vo cot (%r)" % line[:120], inner.count("|") == 7 and "`" not in inner)

    # ======================================================================== run that voi du lieu gia
    NOW = dt.datetime(2026, 12, 31, 17, 30)  # 00:30 VN 01/01/2027
    UID = "tuan.anh01"
    UNAME = "Trần Tuấn Anh"
    TOKEN = "gsk_" + "A1b2C3d4E5" * 5

    def row(k, t_, q, sess, **kw):
        r = {"id": k, "created_at": t_, "request_id": "rq%d" % k, "session_id": sess, "user_id": UID,
             "user_name": UNAME, "factory_code": "FAC01", "channel": "web", "question": q, "answer_kind": "data",
             "entity": "production", "result_rows": 3, "status_code": 200, "error_code": None, "latency_ms": 900,
             "tra_loi": "x", "vote": "down", "ly_do": "sai"}
        r.update(kw)
        return r

    H = dt.timedelta(hours=1)
    rows_ = [row(1, NOW - 5 * H, "đồng nghĩa: user tuan.anh01 hỏi, email Tuan.Anh01@dongjin.vn", "s1"),
             row(2, NOW - 4 * H, "đồng nghĩa: TRẦN  TUẤN\nANH gọi 0912 345\n678", "s2"),
             row(3, NOW - 3 * H, 'luật: a, "b"\nc, khoá %s' % TOKEN, "s3"),
             row(4, NOW - 2 * H, "lương của trần tuấn anh", "s4")]
    MA = (("đồng nghĩa", "tu_dong_nghia"), ("luật", "luat_nghiep_vu"), ("lương", "ngoai_pham_vi"))

    def llm(payload):
        q = json.loads(payload["messages"][1]["content"])["cau_hoi"]
        ma = next((m for k, m in MA if k in q), "khac")
        return {"choices": [{"message": {"content": json.dumps(
            {"nguyen_nhan": ma, "pham_vi": "tu_lam", "giai_thich": "do %s, sđt 0987 654 321, mã 42" % UID})}}]}

    goc = rs.doc_du_lieu
    rs.doc_du_lieu = lambda dsn, tu, den: ([dict(r) for r in rows_], [])
    try:
        out = os.path.join(t, "run")
        rc = rs.run(out, toi_da=10, dsn="postgresql://x", llm=llm, now=NOW, out=lambda s: None)
    finally:
        rs.doc_du_lieu = goc
    check("run ma 0 (%s)" % rc, rc == 0)
    ngay = "2027-01-01"
    check("ten file theo ngay VN 01/01/2027 (%s)" % sorted(os.listdir(out)),
          sorted(os.listdir(out)) == sorted([ngay + x for x in (".json", ".md", "-viec.md", "-hoi.csv")]))
    rep = json.load(open(os.path.join(out, ngay + ".json"), encoding="utf-8"))
    check("LLM ghi pham_vi tu_lam cho luong -> cam", rep["de_xuat"]["cam"].get("ngoai_pham_vi", {}).get("so_cau") == 1)
    for f in (ngay + "-viec.md", ngay + "-hoi.csv", ngay + ".md"):
        s = open(os.path.join(out, f), encoding="utf-8-sig").read()
        low = s.lower()
        check("%s khong co user_id" % f, UID not in low)
        check("%s khong co email" % f, "@dongjin" not in low)
        check("%s khong co ten (ke ca 2 dau cach / xuong dong)" % f, "tuấn anh" not in low and "tuấn  anh" not in low)
        check("%s khong co sdt bi xuong dong" % f, "0912 345 678" not in s and "345\n678" not in s)
        check("%s khong co sdt trong giai thich LLM" % f, "654" not in s)
        check("%s khong co token dai" % f, TOKEN not in s)
    rr = list(csv.reader(io.StringIO(open(os.path.join(out, ngay + "-hoi.csv"), encoding="utf-8-sig").read())))
    check("csv run 10 cot moi dong", all(len(r) == 10 for r in rr) and len(rr) == 2)
    check("csv run ngay 2027-01-01", rr[1][1] == ngay)

    # ======================================================================== --khong-llm: 0 viec, khong goi LLM
    goi = []
    rs.doc_du_lieu = lambda dsn, tu, den: ([dict(r) for r in rows_], [])
    try:
        out2 = os.path.join(t, "run2")
        rc = rs.run(out2, khong_llm=True, dsn="postgresql://x", llm=lambda p: goi.append(1), now=NOW,
                    out=lambda s: None)
    finally:
        rs.doc_du_lieu = goc
    rep = json.load(open(os.path.join(out2, ngay + ".json"), encoding="utf-8"))
    check("--khong-llm 0 viec / 0 hoi / 0 luot", rc == 0 and not goi and not rep["de_xuat"]["viec"]
          and not rep["de_xuat"]["hoi"] and rep["pham_vi"]["chua_phan_loai"] == 4)
    viec = open(os.path.join(out2, ngay + "-viec.md"), encoding="utf-8").read()
    check("--khong-llm viec.md 0 viec", "TỰ LÀM 0 việc" in viec and "###" not in viec)
finally:
    shutil.rmtree(t)

# ============================================================================ dong BACKLOG nhap: backtick / request_id null
_r = [rec("sản lượng `line` A | B", ma="loi_ma", rid="")]
_r[0]["request_id"] = None
_dx = de_xuat(_r)
_dong = rs._viec_md(_dx["viec"][0], "2026-10-04")[1]
_inner = _dong.split("`", 1)[1].rsplit("`", 1)[0]
check("dong BACKLOG nhap: backtick trong cau khong pha khoi code (%r)" % _dong, "`" not in _inner)
check("request_id null -> id ca eval khong la 'RS-None' (%s)" % _dx["viec"][0]["ca_eval"]["id"],
      _dx["viec"][0]["ca_eval"]["id"] != "RS-None")

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
sys.exit(1 if fails else 0)
