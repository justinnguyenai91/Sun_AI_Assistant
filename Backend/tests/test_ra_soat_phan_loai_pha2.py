# -*- coding: utf-8 -*-
"""Tester B56c vong 2 — thu pha ban sua 398581b (app.ra_soat): SDT +84 / (028) / cham / gach / tab, email co '+' /
subdomain / %40, khoa co tien to ngan, URL co token trong query, ma nghiep vu dai >= 32 (che nham), backtick 2-3 lien
trong ca eval, ReDoS, quet file -viec.md / -hoi.csv / .md / .json sau run(). Khong DB, khong Groq.
Chi ghi vao tempfile.mkdtemp(). Chay: python tests/test_ra_soat_phan_loai_pha2.py (tu thu muc Backend).
"""
import csv
import datetime as dt
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time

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


def ghi_chu(name, cond):
    """Khong tinh la hong: gioi han theo thiet ke, chi in ra de nguoi dieu phoi biet."""
    if not cond:
        print("GHI CHU", name)


# ============================================================================ SDT VN — phai che het
SDT = ["gọi +84 912 345 678 nhé", "gọi +84 9123 45678", "+84-912-345-678", "+84.912.345.678", "84912345678",
       "(+84) 912 345 678", "+84 (0) 912 345 678", "số (028) 3812 3456", "số (028)3812-3456", "số 028.3812.3456",
       "số 028-3812-3456", "0912.345.678", "0912-345-678", "0912  345  678", "0912\n345\n678", "0912\t345\t678",
       "Tel:0912345678", "sđt:0912345678.", "gọi 0912 345 678, 0987.654.321", "0912345678", "０９１２３４５６７８"]
for s in SDT:
    out = rs._mot_dong(s)
    check("SDT che: %r -> %r" % (s, out), not re.search(r"[0-9]{3}", out))
# xuong dong / tab nhieu hon 3: che() tho de lot, nhung _mot_dong gop truoc nen file khong lot
for s in ["0912\n\n\n\n345678", "0912\t\t\t\t345\t\t\t\t678"]:
    check("_mot_dong che SDT cach >3 khoang trang %r" % s, "[sđt]" in rs._mot_dong(s))
# KHONG che nham so khong phai SDT
for s in ["sản lượng 12345 cái", "ngày 31/12/2026", "lệnh 012345678901", "năm 2026 tháng 12", "PO 0123-45",
          "ca 1 ca 2 ca 3"]:
    ghi_chu("so khong phai SDT bi che: %r -> %r" % (s, rs.che(s)), "[sđt]" not in rs.che(s))
# Dinh vao chu: \w-lookaround -> lot (gioi han thiet ke)
for s in ["sđt_0912345678", "0912345678abc"]:
    ghi_chu("SDT dinh chu/_ lot: %r -> %r" % (s, rs.che(s)), "345678" not in rs.che(s))

# ============================================================================ email
EM = ["tuan.anh+mes@mail.dongjin.co.kr", "a.b@sub.sub2.dongjin.com.vn", "TUAN@DONGJIN.VN", "tuan%40dongjin.vn",
      "x_y-z@dong-jin.vn", "user+tag+2@a.b.c.d.e.f.g.h", "ＴＵＡＮ＠ＤＯＮＧＪＩＮ．ＶＮ"]
for e in EM:
    out = rs._mot_dong("hỏi %s nhé" % e)
    check("email che: %r -> %r" % (e, out), "@" not in out and "%40" not in out and "dongjin" not in out.lower()
          and out.startswith("hỏi ") and out.endswith(" nhé"))
# email co ten nguoi dung truoc @ — email che truoc ten, khong ra "[người dùng]@..."
out = rs.che("mail Tuan.Anh01@dongjin.vn", ["tuan.anh01"])
check("email trung user_id -> [email] (%r)" % out, out == "mail [email]")
ghi_chu("email viet cach '@' lot: %r" % rs.che("tuan.anh @ dongjin.vn"), "tuan.anh" not in rs.che("tuan.anh @ dongjin.vn"))

# ============================================================================ khoa
KHOA = ["gsk_abc123", "sk-abcdef", "sk_live_abcdef", "ghp_1234567", "gho_abcdefg", "ghu_abcdefg", "ghs_abcdefg",
        "github_pat_11ABCDEFG", "xoxb-12345-abc", "xoxp-123456", "Bearer abc.def.ghi", "GSK_ABCDEF12",
        "ghp_" + "x" * 36, "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abcdefghijk", "a" * 32, "A1b2" * 10]
for k in KHOA:
    out = rs._mot_dong("khoá %s ok" % k)
    check("khoa che: %r -> %r" % (k, out), out == "khoá [khoá] ok")
# khoa trong URL query
for u, bi_mat in [("https://api.x.com/v1?api_key=gsk_abc12345", "abc12345"),
                  ("https://x.com/?access_token=" + "a1" * 20, "a1a1a1"),
                  ("https://x.com/cb#token=" + "Z9" * 20, "Z9Z9"),
                  ("https://user:pass@mes.dongjin.vn/x", "pass")]:
    out = rs._mot_dong(u)
    check("URL token che: %r -> %r" % (u, out), bi_mat not in out)
ghi_chu("URL token ngan (<32, khong tien to) lot: %r" % rs.che("https://x.com/?token=abcdef123456"),
        "abcdef123456" not in rs.che("https://x.com/?token=abcdef123456"))
# Khong che nham chu thuong
for s in ["tại task-force", "mask-123456", "sk_", "desk-top", "ask-me", "dong 31 ky tu " + "x" * 31]:
    check("khong che nham %r -> %r" % (s, rs.che(s)), "[khoá]" not in rs.che(s))
ghi_chu("'bearer tokens là gì' bi che nham: %r" % rs.che("bearer tokens là gì"),
        "[khoá]" not in rs.che("bearer tokens là gì"))
# Ma nghiep vu / ten cot dai >= 32: che nham (anh huong doc cau, ca eval tai hien)
for s in ["DJVN1-20260930-LINE03-SHIFT-A-0001", "PO-2026-09-30-000123-TMS-FAC01-ABCD",
          "bao_cao_san_luong_thang_9_nha_may_TMS.xlsx", "fact_production_order.defect_qty",
          "t_box_label_production_detail.i_reason_cancle_detail"]:
    ghi_chu("ma nghiep vu >=32 bi che nham: %r -> %r" % (s, rs.che("mã " + s)), s in rs.che("mã " + s))

# ============================================================================ thu tu che: ten giua khoa / sdt giua ten
TOK = "gsk_" + "Ab9" * 12
out = rs.che("khoá %s và user tuananh" % TOK.replace("Ab9Ab9", "Ab9tuananhAb9", 1), ["tuananh"])
check("ten nam giua khoa khong cat khoa thanh manh lot (%r)" % out, "Ab9" not in out and "[người dùng]" in out)
out = rs.che("Trần Tuấn Anh 0912345678 tuan.anh01@dongjin.vn", ["Trần Tuấn Anh", "tuan.anh01"])
check("ten + sdt + email cung cau (%r)" % out, out == "[người dùng] [sđt] [email]")

# ============================================================================ ReDoS: chuoi dai gan khop, moi ham < 1s
TEN = ["Trần Tuấn Anh", "tuan.anh01"]
for s in ["a" * 60000 + "!", "0 " * 30000, "+(" * 30000, "a." * 30000 + "@", "a@" * 30000, "Bearer " + " " * 60000,
          "-" * 60000 + "@x", ("0" + " " * 3) * 20000, "9-" * 30000, ("a" * 63 + ".") * 1000, "gsk_" * 20000,
          "x%40" * 20000, ("Trần " * 20000), ("(0" + "1 " * 11) * 3000, "\t" * 60000 + "0", "https://" * 10000]:
    t0 = time.process_time()
    rs._mot_dong(s)
    rs.che(s, TEN)
    dt_ = time.process_time() - t0
    check("ReDoS %r... len %d: %.2fs" % (s[:12], len(s), dt_), dt_ < 1.0)


# ============================================================================ backtick 2 / 3 lien trong ca eval / BACKLOG
def viec_cua(q, gt="Hiểu sai ý", rid="rq1", nha_may="FAC01"):
    r = [{"request_id": rid, "nhom": ["down"], "cau_hoi": q, "nha_may": nha_may,
          "chan_doan": {"nguyen_nhan": "loi_ma", "giai_thich": gt, "pham_vi": None, "loi": None}}]
    rs.gan_pham_vi(r)
    return rs.sinh_viec(r)["viec"][0]


def code_spans(line):
    """Tach code span theo CommonMark (chuoi backtick mo phai khop dung do dai chuoi dong)."""
    out, i = [], 0
    while i < len(line):
        if line[i] == "`":
            j = i
            while j < len(line) and line[j] == "`":
                j += 1
            run = line[i:j]
            k = j
            while True:
                k = line.find(run, k)
                if k < 0:
                    break
                e = k + len(run)
                if (k == 0 or line[k - 1] != "`") and (e >= len(line) or line[e] != "`"):
                    break
                k = e
                while k < len(line) and line[k] == "`":
                    k += 1
            if k < 0:
                i = j
                continue
            out.append(line[j:k])
            i = k + len(run)
        else:
            i += 1
    return out


for q in ["sản lượng ``line`` A", "```sql select 1```", "kết thúc bằng `", "``", "a ` b `` c ``` d", "`x` | y"]:
    v = viec_cua(q)
    L = rs._viec_md(v, "2026-12-31")
    dong_bl = next(x for x in L if x.startswith("- Dòng BACKLOG nháp:"))
    sp = code_spans(dong_bl)
    check("BACKLOG nhap 1 code span tron cau %r (%d span)" % (q, len(sp)), len(sp) == 1 and sp[0].count("|") == 7)
    dong_ev = next(x for x in L if x.startswith("- Ca eval tái hiện:"))
    sp = code_spans(dong_ev)
    ok = False
    if len(sp) == 1:
        try:
            ok = json.loads(sp[0].strip())["question"] == v["cau_hoi"]
        except ValueError:
            ok = False
    check("ca eval: code span hien thi la JSON hop le, giu nguyen cau %r (%d span)" % (q, len(sp)), ok)

# request_id null: id on dinh giua 2 lan chay, khac nhau giua 2 cau, khong lo sdt
a, b = viec_cua("câu A 0912345678", rid=None), viec_cua("câu A 0912345678", rid=None)
c = viec_cua("câu B", rid=None)
check("RS-q on dinh (%s / %s)" % (a["ca_eval"]["id"], b["ca_eval"]["id"]), a["ca_eval"]["id"] == b["ca_eval"]["id"])
check("RS-q khac cau khac id", a["ca_eval"]["id"] != c["ca_eval"]["id"])
check("RS-q dang RS-q + 10 hex (%s)" % a["ca_eval"]["id"], re.fullmatch(r"RS-q[0-9a-f]{10}", a["ca_eval"]["id"]))
v = viec_cua("x", rid="")
check("request_id rong '' -> khong 'RS-' trơn (%s)" % v["ca_eval"]["id"], v["ca_eval"]["id"] != "RS-")
ghi_chu("request_id null in ra '`None`' trong -viec.md: %r" % [x for x in rs._viec_md(a, "d") if "request_id" in x],
        not any("`None`" in x for x in rs._viec_md(a, "d")))

# ============================================================================ run() ghi file: quet ca 4 file
t = tempfile.mkdtemp()
try:
    NOW = dt.datetime(2026, 12, 31, 17, 30)  # 00:30 VN 01/01/2027
    UID = "minh.nguyen+qa@kr.dongjin.co.kr"
    UNAME = "Nguyễn Văn Minh"
    TOKEN_NGAN = "gsk_Zq81xw"
    TOKEN_DAI = "Zk3" * 12

    def row(k, t_, q, sess, **kw):
        r = {"id": k, "created_at": t_, "request_id": None if k == 3 else "rq%d" % k, "session_id": sess,
             "user_id": UID, "user_name": UNAME, "factory_code": "DJVN1", "channel": "web", "question": q,
             "answer_kind": "data", "entity": "production", "result_rows": 3, "status_code": 200, "error_code": None,
             "latency_ms": 900, "tra_loi": "x", "vote": "down", "ly_do": "sai, gọi +84 912 345 678"}
        r.update(kw)
        return r

    H = dt.timedelta(hours=1)
    rows_ = [row(1, NOW - 5 * H, "đồng nghĩa: gọi +84 912 345 678 hoặc (028) 3812 3456, mail %s" % UID, "s1"),
             row(2, NOW - 4 * H, "đồng nghĩa: NGUYỄN\tVĂN\n\nMINH gọi 0912\n\n\n\n345678, khoá %s" % TOKEN_NGAN, "s2"),
             row(3, NOW - 3 * H, "lỗi mã: ``code`` https://x.vn/?access_token=%s 028.3812.3456" % TOKEN_DAI, "s3"),
             row(4, NOW - 2 * H, "hiển thị: ```\nselect 1\n``` của minh.nguyen+qa%40kr.dongjin.co.kr", "s4")]
    MA = (("đồng nghĩa", "tu_dong_nghia"), ("lỗi mã", "loi_ma"), ("hiển thị", "hien_thi"))

    def llm(payload):
        q = json.loads(payload["messages"][1]["content"])["cau_hoi"]
        ma = next((m for k, m in MA if k in q), "khac")
        return {"choices": [{"message": {"content": json.dumps(
            {"nguyen_nhan": ma, "giai_thich": "sđt (028) 3812 3456, %s" % TOKEN_NGAN})}}]}

    goc = rs.doc_du_lieu
    rs.doc_du_lieu = lambda dsn, tu, den: ([dict(r) for r in rows_], [])
    try:
        out = os.path.join(t, "run")
        rc = rs.run(out, toi_da=10, dsn="postgresql://x", llm=llm, now=NOW, out=lambda s: None)
    finally:
        rs.doc_du_lieu = goc
    check("run ma 0 (%s)" % rc, rc == 0)
    ngay = "2027-01-01"
    BI_MAT = {"user_id": "minh.nguyen", "email domain": "kr.dongjin", "ten": "văn minh", "sdt 912": "912 345",
              "sdt 345678": "345678", "sdt 3812": "3812", "khoa ngan": "zq81xw", "khoa dai": TOKEN_DAI.lower()}
    for f in (ngay + "-viec.md", ngay + "-hoi.csv", ngay + ".md", ngay + ".json"):
        p = os.path.join(out, f)
        if not os.path.exists(p):
            check("%s ton tai" % f, False)
            continue
        s = open(p, encoding="utf-8-sig").read()
        if f.endswith(".json"):
            s = json.dumps(json.loads(s), ensure_ascii=False)  # bo \\n escape de tim theo noi dung
            s = s.replace("\\n", "\n").replace("\\t", "\t")
        low = " ".join(s.lower().split())
        for nhan, x in BI_MAT.items():
            check("%s khong co %s" % (f, nhan), x not in low)
        check("%s khong co '@'" % f, "@" not in s and "%40" not in s)
    viec = open(os.path.join(out, ngay + "-viec.md"), encoding="utf-8").read()
    check("viec.md co RS-q cho request_id null", "RS-q" in viec and "RS-None" not in viec)
    for line in viec.splitlines():
        if line.startswith("- Ca eval tái hiện:"):
            sp = code_spans(line)
            check("viec.md ca eval 1 code span (%d): %r" % (len(sp), line[:90]), len(sp) == 1)
    rr = list(csv.reader(io.StringIO(open(os.path.join(out, ngay + "-hoi.csv"), encoding="utf-8-sig").read())))
    check("csv 10 cot moi dong", all(len(r) == 10 for r in rr))
finally:
    shutil.rmtree(t)

print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "HONG", fails, n))
sys.exit(1 if fails else 0)
