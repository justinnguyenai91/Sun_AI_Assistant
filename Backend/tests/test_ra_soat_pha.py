# -*- coding: utf-8 -*-
"""B56b — tester thu pha job ra soat (app.ra_soat): che du lieu ca nhan (email co dau / trong URL, SDT +84 / cham /
cach / ngoac, ten nguoi dung hoa thuong / NFD, emoji, chuoi dai), ranh gioi luat (15 s, 3 phut, 30 phut, tu/den),
hai phien xen ke, mot cau nhieu nhom, du lieu cu "empty" + cau duoi tu choi, khoa (song song -> ma 3, khoa mo coi
cu -> chiem lai, khoa moi -> ma 3), ngay VN qua 31/12 -> 01/01, answer_kind abstain khong doi nhanh khac.
Khong DB, khong Groq, khong MES. Chi thu muc mkdtemp, xoa dung bien do.
Chay: python tests/test_ra_soat_pha.py (tu thu muc Backend).
"""
import datetime as dt
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unicodedata

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from app import ra_soat as rs  # noqa: E402
from app import response_blocks as rb  # noqa: E402
from app.dw import job_dem  # noqa: E402

fails = 0
n = 0
biet = []  # lo hong da biet, chua sua — in ra, khong lam HONG bo (bao trong LOI TIM THAY / NEN SUA SAU)


def check(name, cond):
    global fails, n
    n += 1
    if not cond:
        fails += 1
        print("SAI ", name)


def ghi_nhan(name, cond):
    """Hanh vi mong muon nhung chua dat — chi ghi lai."""
    if not cond:
        biet.append(name)
        print("BIET", name)


T0 = dt.datetime(2026, 10, 3, 2, 0, 0)
M = dt.timedelta(minutes=1)
S = dt.timedelta(seconds=1)
_id = [0]


def row(t, q="sản lượng hôm qua", kind="data", sess="s1", user="u1", **kw):
    _id[0] += 1
    r = {"id": _id[0], "created_at": t, "request_id": "req%d" % _id[0], "session_id": sess, "user_id": user,
         "user_name": "Nguyễn Văn An", "factory_code": "FAC01", "channel": "web", "question": q, "answer_kind": kind,
         "entity": "production", "result_rows": 3, "status_code": 200, "error_code": None, "latency_ms": 1200,
         "tra_loi": "Sản lượng là ...", "vote": None, "ly_do": None}
    r.update(kw)
    return r


# ============================================================================ che: email
for s in ("liên hệ nguyễn.văn.a@dongjin.vn nhé", "mail tuấn@dongjin.com.vn", "x a.b+c@sub.dongjin.co.kr.",
          "EMAIL: AN.NGUYEN@DONGJIN.VN", "xem https://mes.vn/x?email=a.b@c.com&y=1"):
    out = rs.che(s)
    check("che email %r -> %r" % (s, out), "@" not in out and "[email]" in out)
# Vong 2 (dieu phoi chuyen PHAI SUA): cac ca BIET da sua -> thanh ca chan
check("email ma hoa URL %40 duoc che", "abc" not in rs.che("https://mes.vn/u?mail=abc%40gmail.com"))
check("email ma hoa URL %40 viet hoa / trong cau", "an.b" not in rs.che("gửi an.b%40Dongjin.VN nhé"))
_u = rs.che("https://tuananh:matkhau9@mes.dongjin.vn/x")
check("ten dang nhap trong URL user:pass@host duoc che (%r)" % _u,
      "tuananh" not in _u and "matkhau9" not in _u and "mes.dongjin.vn" in _u)
check("URL chi co user@host cung che", "tuananh" not in rs.che("ftp://tuananh@files.vn/a"))
# Cat truoc khi che (_che_cat): email vat qua moc cat khong de lai "ab@dong"
_s = "x" * 495 + " ab.cd@dongjin.vn hết"
check("_che_cat: email vat moc cat khong lo (%r)" % rs._che_cat(_s, 500)[-12:],
      "ab.cd" not in rs._che_cat(_s, 500) and "@" not in rs._che_cat(_s, 500))

# ============================================================================ che: so dien thoai
for s in ("+84 912 345 678", "+84912345678", "0912.345.678", "091 234 5678", "0912-345-678", "84-912-345-678",
          "024 3555 1234", "02435551234", "sđt:0912345678.", "0912345678😀"):
    out = rs.che("gọi " + s)
    check("che sdt %r -> %r" % (s, out), "345" not in out and "[sđt]" in out)
check("che sdt (0912) 345 678", "345 678" not in rs.che("gọi (0912) 345 678"))
check("che sdt (+84) 912345678", "912345678" not in rs.che("gọi (+84) 912345678"))
check("che sdt +84 (0) 912 345 678", "345 678" not in rs.che("gọi +84 (0) 912 345 678"))
_fw = rs.che("gọi ０９１２３４５６７８")
check("che sdt chu so toan goc ０９１２３４５６７８ (%r)" % _fw, "３４５" not in _fw and "345" not in _fw
      and "[sđt]" in _fw)
check("che sdt toan goc co dau +８４", "345" not in rs.che("gọi ＋８４ ９１２ ３４５ ６７８"))
for s in ("(2026) 10 01", "(OEE 84.5%)", "(line 12) 3500", "(+5) 12345678", "(1234) 567 890"):
    check("ngoac khong phai sdt giu nguyen %r -> %r" % (s, rs.che(s)), rs.che(s) == s)
check("hai sdt lien nhau deu che", "987" not in rs.che("0912345678 0987654321"))
# Khong che nham so lieu
for s in ("ngày 01.10.2026 tới 03.10.2026", "sản lượng 840123456 cái", "line 12 được 3500 sp", "OEE 84.5%",
          "từ 2026-10-01 đến 2026-10-03", "model 10101-RA1", "máy TMS-012-0001"):
    check("khong che so lieu %r -> %r" % (s, rs.che(s)), rs.che(s) == s)

# ============================================================================ che: ten nguoi dung
check("ten hoa toan bo", rs.che("Hỏi bởi NGUYỄN VĂN A", ["Nguyễn Văn A"]) == "Hỏi bởi [người dùng]")
check("ten la ky tu regex khong vo", rs.che("user a.b(c)*", ["a.b(c)*"]) == "user [người dùng]")
check("ten la user_id email: che ca chuoi", "an.nguyen" not in rs.che("của an.nguyen@dongjin.vn", ["an.nguyen@dongjin.vn"]))
check("ten dai truoc ten ngan (khong de lai mau)",
      rs.che("Nguyễn Văn Anh", ["Nguyễn Văn An", "Nguyễn Văn Anh"]) == "[người dùng]")
check("ten None / rong khong vo", rs.che("abc", [None, "", "  "]) == "abc")
check("ten NFD van duoc che", "Nguy" not in rs.che(unicodedata.normalize("NFD", "Hỏi bởi Nguyễn Văn A"),
                                                       ["Nguyễn Văn A"]))
check("ten co hai dau cach van duoc che", "Nguy" not in rs.che("Hỏi bởi Nguyễn  Văn A", ["Nguyễn Văn A"]))
check("ten xuong dong / TAB van duoc che", "Nguy" not in rs.che("Hỏi bởi Nguyễn\nVăn\tA", ["Nguyễn Văn A"]))
check("ten NFD trong danh sach ten van che van ban NFC",
      "Nguy" not in rs.che("Hỏi bởi Nguyễn Văn A", [unicodedata.normalize("NFD", "Nguyễn  Văn A")]))
ghi_nhan("ten nguoi thu ba (khong co trong request_log) duoc che",
         "Hoa" not in rs.che("chị Nguyễn Thị Hoa hỏi sản lượng"))
check("che None / so", rs.che(None) == "" and rs.che(123) == "123")
check("emoji giu nguyen", rs.che("👍 ok 🏭") == "👍 ok 🏭")

# Chuoi dai: tran thoi gian (cau hoi da bi meter cat 500, tra loi app cat 4000)
t = time.time()
rs.che("x " * 5000 + "a" * 4000 + " 0912345678 " + "b.c@d.e " * 200)
dt_che = time.time() - t
check("che 14k ky tu < 2 s (%.2f s)" % dt_che, dt_che < 2)
t = time.time()
rs.che("a" * 16000 + "@" + "b" * 100)
dt_che = time.time() - t
check("che chuoi 16k khong dau cach + '@' < 1 s (%.2f s, regex email bac 2)" % dt_che, dt_che < 1)
t = time.time()
rs.che(("a" * 60 + ".") * 300 + "@" + "b." * 2000)
dt_che = time.time() - t
check("che chuoi cham / '@' / domain dai < 1 s (%.2f s)" % dt_che, dt_che < 1)

# an_danh: phien khong co session_id, user_id None, ten trong tra_loi / cau_ke / ly_do
_id[0] = 0
rows = [row(T0, "hỏi lại giúp Trần Thị Bình", sess=None, user="binh.tran", user_name="Trần Thị Bình", vote="down",
            ly_do="gọi Trần Thị Bình +84 912 345 678", tra_loi="Chào binh.tran, ..."),
        row(T0 + M, "OEE", sess="s9", user=None, user_name=None, status_code=500),
        row(T0 + 2 * M, "OEE line 1 của binh.tran", sess="s9", user=None, user_name=None, status_code=502)]
fl, dem, tong = rs.phan_loai(rows, T0, T0 + dt.timedelta(hours=1), T0 + dt.timedelta(hours=1))
recs = rs.an_danh(rs.xep_uu_tien(fl), rows)
dump = json.dumps(recs, ensure_ascii=False)
for bad in ("Trần Thị Bình", "binh.tran", "912 345", '"s9"'):
    check("an_danh khong lo %r" % bad, bad not in dump)
check("user None + session -> van danh so phien", all(r["phien"].startswith("phiên #") for r in recs))
p = [rs.payload_cho(r) for r in recs]
check("payload Groq khong lo ten / sdt", "Trần Thị Bình" not in json.dumps(p, ensure_ascii=False)
      and "345 678" not in json.dumps(p, ensure_ascii=False))

# 429 nhan qua chuoi con "429": loi 413 co so token chua "429" khong duoc coi la 429 (dung som ca bao cao)
check("Groq 413 'Requested 14290 tokens' KHONG phai 429",
      not rs._la_429(RuntimeError("Groq HTTP 413: Request too large: Limit 8000, Requested 14290 tokens")))
check("Groq 429 that duoc nhan", rs._la_429(RuntimeError("Groq HTTP 429: rate limit")))
check("'HTTP 429' khong kem chu rate limit van nhan", rs._la_429(RuntimeError("Groq HTTP 429: too many")))
check("chat_sync het key (dang bi gioi han) van nhan",
      rs._la_429(RuntimeError("Toan bo 3 key Groq dang bi gioi han (key som nhat con 50s): khong ro")))
check("loi 500 co id chua 429 khong phai 429", not rs._la_429(RuntimeError("Groq HTTP 500: req_4290abc")))

# ============================================================================ luat: ranh gioi
check("cham 15000 khong, 15001 co", rs.luat_don(row(T0, latency_ms=15000)) == set()
      and rs.luat_don(row(T0, latency_ms="15001")) == {"cham"})
check("latency am / 0 khong cham", rs.luat_don(row(T0, latency_ms=-5)) == set())
check("status chuoi '500' -> loi", rs.luat_don(row(T0, status_code="500")) == {"loi"})
check("status 600 la -> van loi (>=500)", "loi" in rs.luat_don(row(T0, status_code=600)))


def ctx(rows, het=None):
    return rs.luat_ngu_canh(rows, het or T0 + dt.timedelta(hours=5))


_id[0] = 0
a, b = row(T0, "sản lượng"), row(T0 + 3 * M, "Sản lượng!!")
check("dung 3 phut 0 giay -> hoi lai", ctx([a, b]) == {0: {"hoi_lai_cung_y"}})
a, b = row(T0, "sản lượng"), row(T0 + 3 * M + dt.timedelta(microseconds=1), "sản lượng")
check("3 phut + 1 micro giay -> khong", ctx([a, b]) == {})
a, b = row(T0, "OEE"), row(T0 + 10 * S, "OEE", kind="clarify")
check("cau KE la clarify van tinh cau truoc hoi lai", ctx([a, b]).get(0) == {"hoi_lai_cung_y"})
a = row(T0, "hôm qua", kind="clarify")
b = row(T0 + 30 * M, "sản lượng hôm qua")
check("clarify, cau ke dung 30 phut -> khong bo", ctx([a, b]) == {})
b = row(T0 + 30 * M + S, "sản lượng hôm qua")
check("clarify, cau ke 30 phut 1 giay -> bo", ctx([a, b]) == {0: {"clarify_bo"}})
check("clarify khong cau ke, het_han = +30p - 1s -> chua tinh", ctx([a], T0 + 30 * M - S) == {})

# Hai phien xen ke (cung user, khac session) — cau ke phai lay trong DUNG phien
_id[0] = 0
r = [row(T0, "sản lượng tháng 9", sess="A"),
     row(T0 + 20 * S, "tồn kho vật tư X", sess="B"),
     row(T0 + 40 * S, "sản lượng tháng 9 nhé", sess="A"),
     row(T0 + 60 * S, "hôm qua", sess="B", kind="clarify"),
     row(T0 + 80 * S, "dừng máy", sess="A")]
c = ctx(r, T0 + dt.timedelta(hours=2))
check("xen ke: A0 hoi lai voi A2 (khong bi B1 chen) (%s)" % c, c.get(0) == {"hoi_lai_cung_y"})
check("xen ke: B3 clarify bo du A4 ngay sau", c.get(3) == {"clarify_bo"})
check("xen ke: B1 khong hoi lai", 1 not in c)
fl, dem, tong = rs.phan_loai(r, T0, T0 + dt.timedelta(hours=1), T0 + dt.timedelta(hours=2))
f0 = [f for f in fl if f[0] is r[0]][0]
check("xen ke: cau ke cua A0 la A2", f0[2] is r[2])

# Hai user dung cung session_id "default" xen ke: khong tron
_id[0] = 0
r = [row(T0, "sản lượng", sess="default", user="u1"), row(T0 + S, "sản lượng", sess="default", user="u2"),
     row(T0 + 2 * S, "OEE", sess="default", user="u1")]
check("cung session khac user: khong ghep u1-u2", ctx(r) == {})

# Mot cau dinh nhieu nhom (don + ngu canh), dem moi nhom +1, so_cau_dinh 1
_id[0] = 0
r = [row(T0, "sản lượng tháng 9", vote="down", status_code=500, latency_ms=30000, kind="empty", tra_loi=""),
     row(T0 + M, "sản lượng tháng 9?")]
fl, dem, tong = rs.phan_loai(r, T0, T0 + dt.timedelta(hours=1), T0 + dt.timedelta(hours=2))
check("nhieu nhom: thu tu NHOM (%s)" % (fl[0][1] if fl else None),
      fl and fl[0][1] == ["down", "loi", "hoi_lai_cung_y", "cham", "rong"])
check("nhieu nhom: 1 cau dinh, dem tung nhom 1", len(fl) == 1 and tong == 2 and dem["down"] == dem["loi"] == 1
      and dem["rong"] == 1 and sum(dem.values()) == 5)
recs = rs.an_danh(rs.xep_uu_tien(fl), r)
check("nhieu nhom: ban ghi giu ca 5 nhom", recs[0]["nhom"] == ["down", "loi", "hoi_lai_cung_y", "cham", "rong"])

# Cua so [tu, den): dong dung tu duoc dem, dong dung den khong
_id[0] = 0
r = [row(T0, "x", status_code=500), row(T0 + dt.timedelta(hours=24), "y", status_code=500)]
fl, dem, tong = rs.phan_loai(r, T0, T0 + dt.timedelta(hours=24), T0 + dt.timedelta(hours=25))
check("cua so: tu tinh, den khong (%d)" % tong, tong == 1 and dem["loi"] == 1)

# Du lieu cu "empty" + cau duoi tu choi
CO_DINH = ("Sun không có dữ liệu nhân sự.\n\nMình trả lời được: sản lượng, kế hoạch vs thực tế, OEE, lỗi, dừng máy, "
           "nhập/xuất kho, tồn kho.")
check("empty + cau duoi co dinh VN -> chi ngoai_pham_vi", rs.luat_don(row(T0, kind="empty", tra_loi=CO_DINH))
      == {"ngoai_pham_vi"})
check("empty + cau duoi EN -> chi ngoai_pham_vi",
      rs.luat_don(row(T0, kind="empty", tra_loi="No HR data.\n\nI can answer: output, plan vs actual, OEE"))
      == {"ngoai_pham_vi"})
check("empty + nha may la -> ngoai_pham_vi",
      rs.luat_don(row(T0, kind="empty", tra_loi='Mình không biết nhà máy "ABC123". Hiện Sun')) == {"ngoai_pham_vi"})
check("empty + 'chua ho tro' (khong co dinh) -> rong, khong ngoai pham vi",
      rs.luat_don(row(T0, kind="empty", tra_loi="Không có dữ liệu, kỳ này chưa hỗ trợ")) == {"rong"})
check("empty + tra_loi None -> rong", rs.luat_don(row(T0, kind="empty", tra_loi=None)) == {"rong"})
check("capability co cau 'Mình trả lời được' -> khong nhom",
      rs.luat_don(row(T0, kind="capability", tra_loi=CO_DINH)) == set())
check("abstain + 500 -> ca hai", rs.luat_don(row(T0, kind="abstain", status_code=500)) == {"loi", "ngoai_pham_vi"})
check("kind None khong vo", rs.luat_don(row(T0, kind=None)) == set())

# ============================================================================ answer_kind abstain: khong doi nhanh khac
check("abstain + needs_factory -> clarify", rb.answer_kind({"needs_factory": True, "decision": {"mode": "abstain"}})
      == "clarify")
check("abstain + error -> error", rb.answer_kind({"error": "x", "decision": {"mode": "abstain"}}) == "error")
check("capability giu nguyen", rb.answer_kind({"intent": {"source": "capability"}, "decision": {"mode": "chat"}})
      == "capability")
check("ui giu nguyen", rb.answer_kind({"decision": {"mode": "ui"}}) == "ui")
check("decision khong phai dict -> empty", rb.answer_kind({"decision": "abstain"}) == "empty")
check("data co dong giu nguyen", rb.answer_kind({"decision": {"mode": "data"},
                                                 "planner_result": {"data": [{"a": 1}]}}) == "data")
check("answer_kind 'abstain' vua cot String(40)", len("abstain") <= 40)

# Khe giua hai lan chay hang ngay (den = luc chay): clarify / hoi lai trong 30 phut cuoi cua so hom truoc
D = T0 + dt.timedelta(hours=24)
_id[0] = 0
r = [row(D - 10 * M, "hôm qua", kind="clarify")]
# Vong 2: cua so mac dinh den = luc chay - 30 phut (rs.cua_so) -> hai lan chay hang ngay noi lien, khong mat cau
for lech in (10 * M, 40 * M, 29 * M + 59 * S, 0 * M):
    _id[0] = 0
    now1 = D                       # lan chay hom nay
    now2 = D + dt.timedelta(hours=24)
    r = [row(D - lech, "hôm qua", kind="clarify")]
    tu1, den1, het1 = rs.cua_so(now1)
    tu2, den2, het2 = rs.cua_so(now2)
    check("cua_so noi lien (den1 = tu2)", den1 == tu2 and het1 == now1)
    _, d1, _ = rs.phan_loai(r, tu1, den1, het1)
    _, d2, _ = rs.phan_loai(r, tu2, den2, het2)
    check("clarify %s truoc luc chay duoc dem dung mot lan (hom nay %d, mai %d)"
          % (lech, d1["clarify_bo"], d2["clarify_bo"]), d1["clarify_bo"] + d2["clarify_bo"] == 1)
# Hoi lai cung y o 2 phut cuoi truoc luc chay: lan chay sau thay du hai cau
_id[0] = 0
r = [row(D - 2 * M, "sản lượng line 1"), row(D - M, "sản lượng line 1?")]
_, d1, _ = rs.phan_loai(r, *rs.cua_so(D))
_, d2, _ = rs.phan_loai(r, *rs.cua_so(D + dt.timedelta(hours=24)))
check("hoi lai cung y sat luc chay dem dung mot lan (%d + %d)" % (d1["hoi_lai_cung_y"], d2["hoi_lai_cung_y"]),
      d1["hoi_lai_cung_y"] + d2["hoi_lai_cung_y"] == 1)

# ============================================================================ ngay VN, ranh gioi nam
t = tempfile.mkdtemp(prefix="ra_soat_pha_")
try:
    goc = rs.doc_du_lieu
    rs.doc_du_lieu = lambda dsn, tu, den: ([], [])
    try:
        out = os.path.join(t, "o")
        den = dt.datetime(2026, 12, 31, 17, 0)  # = 01/01/2027 00:00 gio VN
        rc = rs.run(out, den=den, khong_llm=True, dsn="x", now=den, out=lambda s: None)
        check("den 31/12 17:00Z -> file 2027-01-01 (%s)" % os.listdir(out),
              rc == 0 and os.path.exists(os.path.join(out, "2027-01-01.json")))
        den = dt.datetime(2026, 12, 31, 16, 59, 59)
        rs.run(out, den=den, khong_llm=True, dsn="x", now=den, out=lambda s: None)
        check("den 31/12 16:59:59Z -> file 2026-12-31", os.path.exists(os.path.join(out, "2026-12-31.json")))
        check("CLI chi --tu -> den = tu + 24h", rs.main(["--tu", "2026-12-31T00:00", "--khong-llm", "--out-dir", out])
              == 0 and os.path.exists(os.path.join(out, "2027-01-01.json")))
        check("CLI --toi-da am -> khong vo, 0 luot", rs.run(out, toi_da=-3, dsn="x", den=den, now=den,
                                                           llm=lambda p: 1 / 0, out=lambda s: None) == 0)
        check("bang trong -> tong 0, DAT", json.load(open(os.path.join(out, "2026-12-31.json"), encoding="utf-8"))
              ["tong_cau"] == 0)

        # ==================================================================== khoa
        lock = os.path.join(out, rs.LOCK_NAME)
        # Khoa mo coi CU (tien trinh chet giua chung > 2 gio truoc): lan sau chiem lai, khong ket vinh vien
        with open(lock, "w") as f:
            f.write("token=999-dead pid=999999 at=2026-01-01T00:00:00\n")
        cu = time.time() - job_dem.LOCK_STALE_SECS - 60
        os.utime(lock, (cu, cu))
        msgs = []
        rc = rs.run(out, den=den, khong_llm=True, dsn="x", now=den, out=msgs.append)
        check("khoa mo coi cu -> chiem lai, ma 0 (%s)" % rc, rc == 0)
        check("khoa mo coi: co bao 'mo coi'", any("mo coi" in m for m in msgs))
        check("khoa mo coi: xong khong de lai khoa / gac", not os.path.exists(lock)
              and not os.path.exists(lock + ".takeover"))
        # Khoa mo coi MOI (chet < 2 gio): ma 3 cho toi khi du 2 gio (biet truoc, khong ket vinh vien)
        with open(lock, "w") as f:
            f.write("token=999-dead pid=999999 at=2026-01-01T00:00:00\n")
        rc = rs.run(out, den=den, khong_llm=True, dsn="x", now=den, out=lambda s: None)
        check("khoa mo coi moi (<2h) -> ma 3", rc == 3)
        check("ma 3 khong xoa khoa cua nguoi khac", os.path.exists(lock))
        os.remove(lock)  # file do chinh test tao trong mkdtemp
        # File gac .takeover mo coi cu + khoa cu: van chiem duoc
        with open(lock, "w") as f:
            f.write("x\n")
        os.utime(lock, (cu, cu))
        open(lock + ".takeover", "w").close()
        g = time.time() - 3600
        os.utime(lock + ".takeover", (g, g))
        rc = rs.run(out, den=den, khong_llm=True, dsn="x", now=den, out=lambda s: None)
        check("gac mo coi cu + khoa cu -> chiem lai (ma %s)" % rc, rc == 0 and not os.path.exists(lock))

        # Hai lan chay cung luc: mot ben 0, ben kia 3; ben 3 khong ghi bao cao
        ev, go = threading.Event(), threading.Event()

        def doc_cham(dsn, tu, den_):
            ev.set()
            go.wait(10)
            return [], []

        rs.doc_du_lieu = doc_cham
        kq = {}
        th = threading.Thread(target=lambda: kq.setdefault("a", rs.run(out, den=den, khong_llm=True, dsn="x",
                                                                       now=den, out=lambda s: None)))
        th.start()
        ev.wait(10)
        kq["b"] = rs.run(out, den=den, khong_llm=True, dsn="x", now=den, out=lambda s: None)
        go.set()
        th.join(15)
        check("chay song song: ben sau ma 3, ben truoc ma 0 (%s)" % kq, kq.get("b") == 3 and kq.get("a") == 0)
        check("song song xong: khong con khoa", not os.path.exists(lock))
        rs.doc_du_lieu = lambda dsn, tu, den: ([], [])

        # Thu muc ra khong ghi duoc -> loi ro, khong treo
        ro = os.path.join(t, "ro")
        os.makedirs(ro)
        os.chmod(ro, 0o500)
        try:
            rc = rs.run(ro, den=den, khong_llm=True, dsn="x", now=den, out=lambda s: None)
            check("thu muc ra chi doc -> ma 2 (ma %s)" % rc, rc == 2)
        except Exception as e:  # noqa: BLE001
            check("thu muc ra chi doc -> nem %s thay vi ma loi" % type(e).__name__, False)
        finally:
            os.chmod(ro, 0o700)
    finally:
        rs.doc_du_lieu = goc
finally:
    shutil.rmtree(t)

print("BIET (lo hong ghi nhan, khong tinh HONG): %d" % len(biet))
print("%s — %d loi (%d ca)" % ("DAT" if fails == 0 else "CO LOI", fails, n))
sys.exit(1 if fails else 0)
